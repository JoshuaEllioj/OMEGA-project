CURRENT_STATE_SCHEMA=2

def migrate_state_document(doc):
    d=dict(doc);v=int(d.get('schema_version',1))
    if v==1:
        d.setdefault('contradictions',[]);d['schema_version']=2;v=2
    if v!=CURRENT_STATE_SCHEMA:raise ValueError(f'unsupported schema {v}')
    return d
