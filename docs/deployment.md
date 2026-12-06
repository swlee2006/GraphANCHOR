# Deployment scope

## Local development

지원하는 실행은 본인 컴퓨터의 로컬 연구 데모입니다.

```bash
python scripts/department_connection.py run -- scripts/demo_api.py --port 8765 --proposition-provider topdown --semantic-provider off --thinking-mode disabled
```

기본 주소는 `http://127.0.0.1:8765/kg`입니다. 저장소를 GitHub에서 공개하는 것과 이 웹앱을 인터넷 서비스로 운영하는 것은 다른 작업입니다. GitHub 소스 공개만으로 다른 사람이 본인의 PDF·로컬 실행 폴더나 OS 저장소의 API 키를 이용할 수 있게 되지는 않습니다.

## Hosted service

현재 데모에는 운영 서비스에 필요한 사용자 인증, 사용자별 파일·키 격리, 업로드 보관 정책과 추론 사용량 관리가 완성되어 있지 않습니다. 기본 데모 포트를 외부에 그대로 노출하는 배포 절차는 제공하지 않습니다.

향후 호스팅하려면 인증·접근제어, HTTPS, 파일 보관·삭제, 업로드 및 작업 한도와 서버 비밀정보 관리부터 별도로 설계·검증해야 합니다. 브라우저에 모델 서버의 키를 넣는 방식은 사용하지 않습니다.
