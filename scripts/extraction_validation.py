"""Validate scientific source spans separately from uncertain type annotations."""
from copy import deepcopy
from kg_native_qwen import validate
from knowledge_scopes import validate_scopes

MAPPING_ERRORS={'Invalid scoped participant','Focus and reference participants must differ',
                'Resolved scope needs a focus','Unclear scope must not assert roles'}

def validate_with_uncertainty(value,tokens,require_claims=False):
    """Never repair a predicate, participant, condition, token span or claim.

Invalid type-to-participant mappings become explicitly *unclear*, with no
asserted focus/reference/outcome. This loses annotation certainty, not source
facts. Unknown type names, malformed scope fields and invalid source spans
remain errors. The original response and mapping are retained by callers.
"""
    fixed=deepcopy(value);audit=[]
    if not isinstance(fixed,dict) or not isinstance(fixed.get('events'),list):
        return validate(fixed,tokens,require_types=True,require_claims=require_claims),audit
    for index,event in enumerate(fixed['events']):
        if not isinstance(event,dict) or not all(k in event for k in ['type_scopes','types','participants']):continue
        try:validate_scopes(event['type_scopes'],event['types'],event['participants'])
        except (ValueError,TypeError,KeyError) as exc:
            if str(exc) not in MAPPING_ERRORS:raise
            original=deepcopy(event['type_scopes'])
            # A malformed/unknown label must not be silently normalized.
            for scope in event['type_scopes']:
                if not isinstance(scope,dict) or set(scope)!={'type','status','about','reference','outcome'}:raise ValueError('Invalid type scope fields')
                if scope['type'] not in event['types'] or scope['status'] not in {'resolved','unclear'}:raise ValueError('Invalid type scope label')
                scope.update(status='unclear',about=[],reference=[],outcome=[])
            audit.append(dict(event=index,action='withhold_invalid_type_participant_mapping',reason=str(exc),original=original,
                policy='source predicates, participants, conditions, token spans and claim grouping unchanged'))
    return validate(fixed,tokens,require_types=True,require_claims=require_claims),audit
