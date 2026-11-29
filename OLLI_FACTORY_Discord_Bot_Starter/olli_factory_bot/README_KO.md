# OLLI FACTORY Discord 인증 봇

제페토 팔로우 인증 신청을 받고, 관리자가 승인하면 인증 역할을 자동 지급하는 Discord 봇입니다.
제페토 팔로우 여부 자체를 봇이 자동 조회하지는 않습니다. 관리자가 제출된 프로필 링크를 확인한 뒤 승인합니다.

## 기능
- `/olli_setup`: 인증 역할과 관리자 검토 채널 설정
- `/olli_panel`: 인증 신청 버튼 패널 게시
- `/olli_status`: 신청자의 인증 상태 확인
- 신청 모달: 팔로우한 계정 닉네임, 제페토 ID, 본인 프로필 링크
- 관리자 검토 메시지의 승인/거절 버튼
- 승인 시 인증 역할 자동 지급
- 재시작 후에도 신청 내역과 버튼 상태 유지 (SQLite DB)

## 1. Discord Developer Portal
1. https://discord.com/developers/applications 에서 New Application을 누릅니다.
2. Bot 메뉴에서 봇을 추가하고 토큰을 발급합니다.
3. 토큰은 비밀번호처럼 취급하고 누구에게도 보내지 마세요. 코드나 GitHub에 올리지 마세요.
4. OAuth2 > URL Generator에서 `bot`, `applications.commands`를 선택합니다.
5. Bot Permissions에서 `Manage Roles`, `Send Messages`, `Embed Links`, `View Channels`, `Read Message History`를 선택하고 생성된 링크로 서버에 초대합니다.
6. 서버 설정 > 역할에서 봇 역할을 인증 역할보다 위로 올립니다.
7. 인증 전용 채널과 관리자만 볼 수 있는 검토 채널을 만듭니다.
8. 에셋 배포 카테고리/채널은 `@everyone`의 채널 보기 권한을 끄고, 인증 역할에는 채널 보기 권한을 켭니다.

## 2. Railway 배포
1. 코드를 GitHub 비공개 저장소에 업로드합니다.
2. Railway에서 새 프로젝트를 만들고 GitHub 저장소를 연결합니다.
3. 서비스 Variables에 `DISCORD_TOKEN`을 추가합니다.
4. Railway 서비스에 Volume을 추가하고 Mount Path를 `/data`로 지정합니다.
5. Variables에 `DB_PATH=/data/olli_factory.sqlite3`를 지정합니다.
6. 서비스를 배포합니다. 봇이 온라인인지 Deploy Logs에서 확인합니다.
7. Railway는 지속 실행 서비스로 운영하고, 잠자기/서버 중지를 설정하지 않습니다.

## 3. Discord에서 초기 설정
관리자 계정으로 아래 순서대로 실행합니다.
1. `/olli_setup` 실행 후 `verified_role`에 인증 역할, `review_channel`에 관리자 전용 검토 채널 지정
2. `/olli_panel` 실행 후 인증 패널을 게시할 인증 채널 지정
3. 테스트 계정으로 인증 신청
4. 검토 채널에서 프로필 링크를 확인하고 승인 또는 거절 버튼 클릭

## 보안 및 주의
- 봇 토큰을 채팅이나 스크린샷으로 공유하지 마세요.
- 관리자 검토 채널은 관리자만 볼 수 있게 설정하세요.
- 인증 역할은 봇 역할보다 아래에 있어야 합니다.
- 이 봇은 프로필 링크를 제출받고 관리자가 직접 확인하는 방식입니다. 제페토 공식 API 또는 공식 팔로우 검증 수단이 확인되지 않는 한 팔로우 상태를 자동 판정한다고 표시하지 않습니다.
- 배포 채널은 Discord 채널 권한에서 인증 역할만 볼 수 있도록 별도로 잠가야 합니다.
