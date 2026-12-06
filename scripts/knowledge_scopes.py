"""Ground content-type scope in existing D participant indices, not sentence membership."""


def validate_scopes(scopes, types, participants):
    if not isinstance(scopes,list) or len(scopes)!=len(types):raise ValueError("One scope per content type is required")
    seen=set()
    for scope in scopes:
        if not isinstance(scope,dict) or set(scope)!={"type","status","about","reference","outcome"}:raise ValueError("Invalid type scope fields")
        if scope["type"] not in types or scope["type"] in seen:raise ValueError("Invalid or duplicate scoped type")
        seen.add(scope["type"])
        if scope["status"] not in {"resolved","unclear"}:raise ValueError("Unknown type scope status")
        for field in ("about","reference","outcome"):
            values=scope[field]
            if not isinstance(values,list) or any(type(i) is not int or not 0<=i<len(participants)
                or participants[i]["role"].startswith("ARGM") for i in values) or len(set(values))!=len(values):raise ValueError("Invalid scoped participant")
        if set(scope["about"])&set(scope["reference"]):raise ValueError("Focus and reference participants must differ")
        if scope["status"]=="resolved" and not scope["about"]:raise ValueError("Resolved scope needs a focus")
        if scope["status"]=="unclear" and any(scope[f] for f in ("about","reference","outcome")):raise ValueError("Unclear scope must not assert roles")
    return scopes


def resolved_scopes(event, disambiguate=True):
    """Resolve IDs after coreference, so stale pre-resolution concept IDs cannot leak."""
    if event.get("definition_concept_id"):
        cid=event["definition_concept_id"]
        return [dict(type="definition",status="resolved",about_concept_ids=[cid],
            reference_concept_ids=sorted({c for a in event["arguments"] for c in a["concept_ids"]}-{cid}),
            outcome_concept_ids=[],about_event_ids=[],basis="publisher_glossary_subject")]
    scopes=event.get("knowledge_type_scopes")
    if scopes is None:
        return [dict(type=t,status="not_analyzed",about_concept_ids=[],reference_concept_ids=[],
            outcome_concept_ids=[],about_event_ids=[],basis="legacy_scope_unavailable") for t in event.get("knowledge_types",[])]
    validate_scopes(scopes,event.get("knowledge_types",[]),event["arguments"])
    rows=[]
    for scope in scopes:
        row=dict(type=scope["type"],status=scope["status"],basis="D_participant_scope_model_candidate")
        ambiguous=[]
        for field in ("about","reference","outcome"):
            ids=set()
            for i in scope[field]:
                arg=event["arguments"][i];members=set(arg["concept_ids"])
                if disambiguate and len(members)>1:
                    ambiguous.append(dict(role=field,argument_index=i,text=arg.get("text",""),concept_ids=sorted(members)))
                    # A reference phrase can contain several contextual concepts;
                    # retaining them does not assert that each is a focus/measurement.
                    if field=="reference":ids.update(members)
                else:ids.update(members)
            row[field+"_concept_ids"]=sorted(ids)
        row["about_event_ids"]=sorted({eid for i in scope["about"] for eid in event["arguments"][i].get("event_ids",[])})
        if disambiguate:row["ambiguous_participants"]=ambiguous
        if ambiguous and row["status"]=="resolved":row["status"]="partially_resolved"
        rows.append(row)
    return rows
