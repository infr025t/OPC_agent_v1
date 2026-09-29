from fastapi.testclient import TestClient as BaseClient

class TestClient(BaseClient):
    """Existing authenticated API regressions, without bypassing middleware."""
    def __init__(self,*args,**kwargs):
        headers=kwargs.pop('headers',{})
        super().__init__(*args,headers={'X-OPC-Request':'1',**headers},**kwargs)
    def __enter__(self):
        super().__enter__()
        credentials={'username':'test-user','password':'test-password-123'}
        result=self.post('/api/auth/register',json=credentials)
        if result.status_code==409:
            result=self.post('/api/auth/login',json=credentials)
        assert result.status_code==200,result.text
        return self
