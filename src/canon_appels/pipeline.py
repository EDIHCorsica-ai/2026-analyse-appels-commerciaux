"""Orchestration : ASR → diarisation → masquage PII → NLU → résumé → scoring → garde-fous →
contrat de sortie validé.

Chaque étape est chronométrée. Une étape fournie par l'appelant (moteur réel) qui échoue
bascule sur l'implémentation de référence et est marquée dans `degraded_stages` ; la
décision d'écriture reste « en attente » : c'est le CRM qui la prend (writeback.py).
"""

from __future__ import annotations

import logging
import time
from zoneinfo import ZoneInfo

from canon_appels.audit import NULL_AUDIT, AuditLog
from canon_appels.config import EUR_PER_AUDIO_MINUTE, TIMEZONE
from canon_appels.contract import build_contract, validation_errors
from canon_appels.domain import Domain, load_domain
from canon_appels.guardrails import check_analyzable, evaluate, not_analyzable, pending_decision
from canon_appels.interfaces import AsrEngine, Diarizer, NluEngine, Scorer, Summarizer
from canon_appels.models import AsrResult, CallInput, NluResult, ScoreFactor, ScoreResult, Segment
from canon_appels.pii import CATEGORIES, mask_pii
from canon_appels.stages.asr import ReferenceTranscriptAsr
from canon_appels.stages.diarization import ReferenceOrHeuristicDiarizer, build_turns
from canon_appels.stages.nlu import RulesNlu
from canon_appels.stages.scoring import HeuristicScorer
from canon_appels.stages.summary import TemplateSummarizer, not_analyzable_summary

log = logging.getLogger("canon_appels")
TZ = ZoneInfo(TIMEZONE)
JUSTIFICATIONS = {
    "write": "confiance suffisante : écriture soumise aux seuils du CRM",
    "attach_only": "faible confiance : analyse jointe, champs critiques non modifiés, validation humaine requise",
    "none": "appel non analysable : aucune écriture",
}


class ContractError(RuntimeError):
    """Le contrat produit ne valide pas : bug du pipeline, jamais transmis au CRM."""


def _ms(start: float) -> int:
    return int(round((time.perf_counter() - start) * 1000))


class Pipeline:
    def __init__(
        self,
        domain: Domain | None = None,
        *,
        asr: AsrEngine | None = None,
        diarizer: Diarizer | None = None,
        nlu: NluEngine | None = None,
        summarizer: Summarizer | None = None,
        scorer: Scorer | None = None,
        audit: AuditLog = NULL_AUDIT,
        processing_mode: str = "post_call",
    ):
        self.domain = domain or load_domain()
        self.asr = asr or ReferenceTranscriptAsr()
        self.diarizer = diarizer or ReferenceOrHeuristicDiarizer()
        self.rules = RulesNlu(self.domain)
        self.nlu = nlu or self.rules
        self.template = TemplateSummarizer(self.domain)
        self.summarizer = summarizer or self.template
        self.heuristic = HeuristicScorer(self.domain)
        self.scorer = scorer or self.heuristic
        self.audit = audit
        self.processing_mode = processing_mode

    def _with_fallback(self, stage: str, primary, fallback, degraded: list[str], *args):
        if primary is fallback:
            return fallback(*args)
        try:
            return primary(*args)
        except Exception as exc:  # moteur externe : toute erreur bascule sur la référence, signalée
            log.warning("%s en échec, repli sur l'implémentation de référence : %s", stage, exc)
            degraded.append(stage)
            return fallback(*args)

    def analyze(self, call: CallInput) -> dict:
        d = self.domain
        t0 = time.perf_counter()
        latency = dict.fromkeys(("asr", "diarization", "nlu", "summary", "scoring"), 0)
        degraded: list[str] = []

        t = time.perf_counter()
        try:
            asr = self.asr.transcribe(call)
        except Exception as exc:
            asr = AsrResult([], "failed", self.asr.engine, 0.0, None, 0.0, False, error=f"échec ASR : {exc}")
            degraded.append("asr")
        latency["asr"] = _ms(t)

        t = time.perf_counter()
        segments, diarization = self.diarizer.diarize(asr.segments, call.direction)
        latency["diarization"] = _ms(t)
        if diarization.status == "failed":
            degraded.append("diarization")

        # Masquage PII : tout ce qui suit ne voit que du texte masqué.
        counts = dict.fromkeys(CATEGORIES, 0)
        masked: list[Segment] = []
        for s in segments:
            res = mask_pii(s.text)
            for k, v in res.counts.items():
                counts[k] += v
            masked.append(Segment(s.index, s.start_ms, s.end_ms, s.speaker, res.text, s.confidence))
        masked_asr = AsrResult(masked, asr.status, asr.engine, asr.asr_confidence, asr.wer_estimated,
                               asr.audio_seconds, asr.speakers_assigned, asr.error)
        analyzability = check_analyzable(masked_asr, call.duration_seconds)

        if analyzability.analyzable:
            ref = call.started_at.astimezone(TZ).date()
            t = time.perf_counter()
            nlu = self._with_fallback("nlu", self.nlu.analyze, self.rules.analyze, degraded, masked, ref)
            latency["nlu"] = _ms(t)
            t = time.perf_counter()
            summary = self._with_fallback("summary", self.summarizer.summarize, self.template.summarize, degraded,
                                          masked, nlu, call.direction)
            latency["summary"] = _ms(t)
            t = time.perf_counter()
            scoring = self._with_fallback("scoring", self.scorer.score, self.heuristic.score, degraded, nlu, summary, call)
            latency["scoring"] = _ms(t)
            guard = evaluate(masked_asr, diarization, nlu, summary, degraded, call.thresholds, d)
        else:
            nlu = NluResult("failed", self.nlu.method, self.nlu.engine, d.fallback_intent, 0.0, [(d.fallback_intent, 0.0)],
                            [], "neutral", 0.0)
            summary = not_analyzable_summary(d, analyzability.detail or "transcription inexploitable")
            scoring = _metadata_only_score(call)
            guard = not_analyzable(masked_asr, analyzability, call.thresholds)
        latency["total"] = _ms(t0)

        minutes = max(call.duration_seconds, asr.audio_seconds) / 60
        decision = pending_decision(guard["recommended_action"])
        contract = build_contract(
            call=call,
            domain=d,
            asr=asr,
            diarization=diarization,
            segments=masked,
            pii_counts=counts,
            turns=build_turns(masked),
            nlu=nlu,
            summary=summary,
            scoring=scoring,
            guardrails=guard,
            latency_ms=latency,
            degraded=degraded,
            processing_mode=self.processing_mode,
            cost={"estimated_eur": round(minutes * EUR_PER_AUDIO_MINUTE, 5), "audio_minutes": round(minutes, 3),
                  "eur_per_audio_minute": EUR_PER_AUDIO_MINUTE},
            crm_write_back={"status": "pending", "decision": decision, "injected_fields": [], "withheld_fields": [],
                            "justification": JUSTIFICATIONS[decision], "crm_record_id": None, "written_at": None},
        )
        errors = validation_errors(contract, d)
        if errors:
            raise ContractError("; ".join(errors[:5]))
        self.audit.analysis(contract)
        return contract


def _metadata_only_score(call: CallInput) -> ScoreResult:
    return ScoreResult(
        method="heuristic",
        engine=HeuristicScorer.engine,
        priority_score=40 if call.direction == "inbound" else 20,
        lead_quality_score=0.0,
        conversion_probability=0.0,
        resolution_quality=0.0,
        factors=[
            ScoreFactor("non_analysable", "Appel non analysable : écoute humaine requise", -5.0),
            ScoreFactor("metadonnees_seules", "Score fondé sur les seules métadonnées d'appel", 0.0),
        ],
        next_best_action={"type": "rappel", "label": "Écouter l'enregistrement ou rappeler le client", "due_in_hours": 4},
        suggested_status=None,
    )
