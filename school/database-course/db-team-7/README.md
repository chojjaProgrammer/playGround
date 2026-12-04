# 데이터베이스 수업 팀 7

동네 중고거래 서비스의 게시글, 사용자, 채팅을 모델링한 데이터베이스 수업 프로젝트입니다. MySQL 스키마와 테스트 데이터, Flask 조회 API를 담았습니다.

## 파일 구성

| 파일 | 설명 |
| --- | --- |
| [final_query.sql](final_query.sql) | 스키마 생성과 테스트 데이터 입력을 한 번에 실행하는 SQL |
| [query_withoutData.sql](query_withoutData.sql) | 스키마만 생성하는 SQL |
| [임시데이터.sql](임시데이터.sql) | 스키마 생성 후 실행할 테스트 데이터 SQL |
| [ERD 자료](erd) | 데이터베이스 모델링 초안 |
| [api/app.py](api/app.py) | PyMySQL로 실습 DB를 조회하는 Flask API |
| [api/requirements.txt](api/requirements.txt) | Python 실행 의존성 |

## 로컬 실행

1. MySQL Workbench에서 [final_query.sql](final_query.sql)을 새 실습 환경에 한 번 실행해 `carrot_market_db`를 준비합니다.
2. 이 폴더에서 PowerShell 7을 열고 아래 명령을 실행합니다. DB 계정은 `carrot_market_db`의 조회 권한이 있는 계정을 사용합니다. 비밀번호 프롬프트에서 입력한 값은 현재 PowerShell 세션의 환경 변수에 저장됩니다.

```powershell
python -m pip install -r api/requirements.txt
$env:CARROT_DB_USER = Read-Host 'MySQL 계정'
$env:CARROT_DB_PASSWORD = Read-Host 'MySQL 비밀번호' -MaskInput
python api/app.py
```

Flask는 `http://127.0.0.1:5000`에서 실행되며, MySQL은 `127.0.0.1:3306`을 사용합니다. 이 API는 로컬 수업 실습용입니다.

## 조회 API

기존 실습 명세에 따라 네 요청 모두 `GET`과 JSON 본문을 사용합니다. Postman의 Body에서 **raw → JSON**을 선택합니다.

| 경로 | JSON 본문 예시 | 조회 결과 |
| --- | --- | --- |
| `/api/home` | `{"user_id": 1}` | 사용자 주소, 게시글 목록, 미확인 채팅 수 |
| `/api/posts` | `{"post_id": 1}` | 게시글 상세, 판매자, 사진, 찜·조회 수 |
| `/api/chats` | `{"user_id": 1}` | 채팅 목록과 마지막 메시지 |
| `/api/chats/detail` | `{"user_id": 1, "room_id": 1}` | 거래 정보, 상대방, 메시지 목록 |

## 코드 구성

- 프로젝트 함수 `get_connection()`은 DB 접속을 준비합니다. `read_json_body()`와 `read_body_value(data, name, expected_type)`는 요청 본문을 검증합니다. `get_home()`, `get_post_detail()`, `get_chat_list()`, `get_chat_detail()`은 각각 조회 API를 처리합니다.
- Python 표준 라이브러리의 `os.environ.get(name)`으로 환경 변수를 읽습니다.
- Flask의 `Flask(__name__)`과 `app.route(path, methods=["GET"])`로 앱과 경로를 구성합니다. `request.get_json(silent=True)`는 JSON 본문을 읽고, `jsonify(data)`는 JSON 응답을 만듭니다. `app.logger.exception(message)`는 DB 오류를 서버에 기록하고, `app.run(host=..., port=...)`은 로컬 서버를 시작합니다.
- PyMySQL의 `pymysql.connect(host=..., user=..., password=..., database=...)`는 연결 객체를 반환합니다. `connection.cursor()`로 얻은 커서에서 `execute(sql, params)`, `fetchone()`, `fetchall()`을 사용합니다. `DictCursor`는 행을 딕셔너리로 반환하며, `MySQLError`는 DB 오류를 처리할 때 사용합니다.
