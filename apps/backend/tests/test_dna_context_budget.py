"""Context limits are tokens; UTF-8 reservations remain conservative separately."""
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.core.config import Settings
from app.modules.analytics import gemini_worker as worker
from app.modules.analytics.gemini_context import EvidenceUnit, canonical_json, estimate_tokens
from app.modules.analytics.providers.base import PromptKind, StructuredGenerationRequest


class DnaContextBudgetTest(unittest.TestCase):
    def request(self, text):
        return StructuredGenerationRequest(prompt_kind=PromptKind.READER_PROFILE,
            system_instruction='Synthetic system', user_content=text,
            response_schema={'type': 'object'})

    def test_complete_envelope_and_utf8_are_estimated_in_tokens(self):
        request = self.request('lectura ágil ' * 1600)
        envelope = dict(system=request.system_instruction, user=request.user_content,
                        schema=dict(request.response_schema))
        self.assertGreater(len(canonical_json(envelope).encode('utf-8')), 12000)
        self.assertLess(worker._request_context_tokens(request), 12000)
        self.assertEqual(worker._request_context_tokens(request), estimate_tokens(envelope) + 256)

    def test_dna_that_fits_does_not_enter_repeated_reduction(self):
        unit = EvidenceUnit('note:test', 'note', uuid.uuid4(), uuid.uuid4(), {'text':'lectura ágil ' * 1100})
        chunk = dict(evidence=[unit.wire()], hash='synthetic', index=0, total=1)
        settings = Settings(_env_file=None)
        with patch.object(worker, 'profile_evidence_units', return_value=[unit]), \
             patch.object(worker, 'chunk_evidence', return_value=[chunk]), \
             patch.object(worker, '_invoke', return_value={'synthetic': True}) as invoke, \
             patch.object(worker, '_chunk_cache', side_effect=AssertionError('Unnecessary reduction')):
            result, _, _ = worker._summarize_profile(MagicMock(), MagicMock(), {}, {}, settings,
                                                     worker.AttemptBudget(24,100000), dna_context={})
        self.assertEqual(result, {'content': {'synthetic': True}})
        invoke.assert_called_once()
        request = invoke.call_args.args[2]
        self.assertLessEqual(worker._request_context_tokens(request), settings.ai_context_token_budget)

    def test_oversized_context_is_rejected_before_provider_call(self):
        provider = SimpleNamespace(name='gemini', generate_structured=MagicMock())
        with self.assertRaisesRegex(worker.PermanentJobError, 'complete_context_budget_exceeded'):
            worker._invoke_once(MagicMock(), provider, self.request('x' * 100000),
                                worker.AttemptBudget(24,100000), Settings(_env_file=None))
        provider.generate_structured.assert_not_called()

    def test_cached_fragments_reach_synthesis_when_envelope_fits_in_tokens(self):
        unit = EvidenceUnit('note:test', 'note', uuid.uuid4(), uuid.uuid4(), {'text':'A synthetic note'})
        chunks = [dict(evidence=[unit.wire()], hash=str(i), index=i, total=2) for i in range(2)]
        summary = {'evidence_ids':['note:test']}
        settings = Settings(_env_file=None)
        with patch.object(worker, 'profile_evidence_units', return_value=[unit]), \
             patch.object(worker, 'chunk_evidence', return_value=chunks), \
             patch.object(worker, '_chunk_cache', side_effect=[summary, summary, None]), \
             patch.object(worker, '_save_chunk'), \
             patch.object(worker, '_invoke', return_value={'synthetic': True}) as invoke:
            result, _, _ = worker._summarize_profile(MagicMock(), MagicMock(), {'owner_id':uuid.uuid4(), 'model':'synthetic', 'prompt_version':'synthetic'}, {}, settings,
                worker.AttemptBudget(24,100000), dna_context={'synthetic_context':'á' * 7000})
        self.assertEqual(result, {'content': {'synthetic': True}})
        invoke.assert_called_once()
        self.assertEqual(invoke.call_args.args[2].accounting_phase, 'dna_synthesis')
