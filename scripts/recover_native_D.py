"""Conservative, audited recovery of ancillary D schema errors; no new facts/API."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import uuid

from atomic_claims import ground_claim_windows
from kg_native_qwen import parse_response,validate
from kg_bundle import digest
from stable_qwen import atomic_json


def conservative_normalize(value,tokens):
    fixed,windows=ground_claim_windows(value,tokens)
    audit=[dict(action='existing_explicit_claim_window_grounding',detail=w) for w in windows]
    for i,event in enumerate(fixed.get('events',[])):
        for q in event.get('qualifiers',[]):
            if set(q)=={'kind','span'} and q['kind']=='comparison':
                q['kind']='other'
                audit.append(dict(event=i,action='broaden_unsupported_comparison_qualifier_to_other',span=q['span']))
        for scope in event.get('type_scopes',[]):
            if scope.get('status')=='unclear' and any(scope.get(f) for f in ('about','reference','outcome')):
                old={f:deepcopy(scope.get(f)) for f in ('about','reference','outcome')}
                for f in ('about','reference','outcome'):scope[f]=[]
                audit.append(dict(event=i,action='remove_asserted_roles_from_explicitly_unclear_scope',original=old))
    from extraction_validation import validate_with_uncertainty
    fixed,uncertain=validate_with_uncertainty(fixed,tokens,require_claims=True)
    audit.extend(uncertain)
    return fixed,audit


def recover(run):
    """Publish a new projection only when unchanged raw evidence validates afterward."""
    from paper_readiness import revision,read
    from kg_native_demo_build import build
    run=Path(run);analysis=run/'analysis';source=revision(analysis,'events_current.json','events')
    if not (source/'manifest.json').is_file() or not (source/'inputs.json').is_file():return dict(recovered=0)
    manifest=read(source/'manifest.json')
    if manifest.get('component')!='kg_native_qwen_v1' or manifest.get('context_resolution',{}).get('mode')!='off':return dict(recovered=0)
    effort=manifest['models']['reasoning_effort'];folder=source/'qwen_requests'/effort
    records=read(source/'inputs.json');repairs=[]
    for record in records:
        path=folder/(record['id']+'.response.json')
        if not path.is_file():continue
        response=read(path)
        if response.get('status')!='invalid_output' or response.get('finish_reason')!='stop':continue
        try:
            value,_=parse_response(response['raw']);fixed,audit=conservative_normalize(value,record['tokens'])
        except (ValueError,TypeError,KeyError):continue
        if audit:repairs.append((record,path,response,fixed,audit))
    if not repairs:return dict(recovered=0)
    stamp=uuid.uuid4().hex;package=analysis/'D_recovery_packages'/stamp
    package.parent.mkdir(parents=True,exist_ok=True)
    shutil.copytree(folder,package/'qwen_requests'/effort)
    atomic_json(package/'manifest.json',dict(seconds=manifest['seconds'],kind='audited_response_package_not_an_event_graph',
        source_manifest_sha256=digest(source/'manifest.json')))
    audit_rows=[]
    for record,path,response,fixed,audit in repairs:
        recovered=dict(response,status='valid',prediction=fixed,deterministic_recovery=dict(original_status=response['status'],
            source_response_sha256=digest(path),actions=audit,new_model_request=False))
        atomic_json(package/'qwen_requests'/effort/path.name,recovered)
        audit_rows.append(dict(record=record['id'],source_response_sha256=digest(path),actions=audit))
    target=analysis/'event_revisions'/('recovered_'+stamp)
    build(analysis/'bundle',analysis/'propositions',target,paper_limit=sum(r['source']=='paper' for r in records),
          base_limit=sum(r['source']=='base' for r in records),effort=effort,reuse_responses=package,context_mode='off',full_document=True)
    atomic_json(target/'deterministic_recovery_audit.json',dict(recovered=len(repairs),source_revision=str(source.relative_to(analysis)),
        original_files_unchanged=True,new_model_requests=0,repairs=audit_rows,
        policy='Only broaden a nonstandard qualifier category or withhold invalid type-participant mappings as unclear; never invent/drop source events, participants, source spans, qualifiers or conditions.'))
    # Recovery audit is separate from the event artifact manifest; evidence files
    # and all hashes in the new projection have already been validated by build.
    atomic_json(analysis/'events_current.json',dict(directory=str(target.relative_to(analysis))))
    return dict(recovered=len(repairs),new_model_requests=0)


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True)
    print(json.dumps(recover(p.parse_args().run)))
