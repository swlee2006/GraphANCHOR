"""Generic structural scope guard; semantic review has no case-specific exceptions."""
def scope_issue(row,target_text=''):
    if row.get('scope')=='different_scope' and row.get('status') in {'confirmed','partial'}:
        return '서로 다른 적용 범위의 설명이므로 이 연결을 다시 검토해야 합니다.'
    return None
