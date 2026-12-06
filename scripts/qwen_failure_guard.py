"""Thread-safe failure circuit and bounded diagnostics without credentials."""
import re
import threading

class FailureCircuit:
    def __init__(self,threshold=3):
        self.threshold=threshold;self.consecutive=0;self.valid=0;self.failed=0
        self.tripped=False;self.lock=threading.Lock()

    def record(self,valid):
        with self.lock:
            self.valid+=int(valid);self.failed+=int(not valid)
            self.consecutive=0 if valid else self.consecutive+1
            self.tripped=self.tripped or self.consecutive>=self.threshold
            return self.tripped

def safe_error(exc,secrets=()):
    body=getattr(exc,"body",None)
    if not isinstance(body,dict):return {}
    error=body.get("error",body)
    if not isinstance(error,dict):return {}
    result={}
    for key in ("message","code","param","type"):
        value=error.get(key)
        if value is None:continue
        value=str(value)
        for secret in secrets:
            if secret:value=value.replace(secret,"[REDACTED]")
        value=re.sub(r"(?i)Bearer\s+\S+|sk-[A-Za-z0-9_-]+","[REDACTED]",value)
        result[key]=value[:500]
    return result
