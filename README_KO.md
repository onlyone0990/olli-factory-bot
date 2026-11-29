# OLLI FACTORY Discord Bot v2

이 버전은 **저장소 최상위(root)에 실행 파일이 바로 있는 구조**입니다. 기존처럼 여러 겹의 폴더 안에 들어 있지 않으므로 Railway의 Root Directory를 따로 지정할 필요가 없습니다.

## 자동으로 만들어지는 Discord 채널

관리자가 서버에서 `/olli_setup`을 한 번 실행하면 다음 항목을 자동 생성합니다.

- 역할: `제페토 인증`
- 카테고리: `OLLI FACTORY · 인증`
  - `#인증-신청` — 모든 멤버가 인증 신청 가능
  - `#인증-검토` — 관리자와 봇만 볼 수 있음
- 카테고리: `OLLI FACTORY · 에셋`
  - `#에셋-배포` — `제페토 인증` 역할을 받은 멤버만 볼 수 있음

이미 같은 이름의 역할/카테고리/채널이 있으면 가능한 한 재사용합니다.

## 명령어

- `/olli_setup` : 역할, 카테고리, 채널, 인증 신청 패널 자동 생성
- `/olli_create_channel channel_name access` : 에셋 카테고리에 채널 추가
  - `인증된 멤버만`
  - `모든 서버 멤버`
  - `관리자만`
- `/olli_panel` : 인증 신청 패널 다시 게시
- `/olli_status` : 내 신청 상태 확인

신청자는 팔로우한 제페토 계정 닉네임, 제페토 ID, 본인 프로필 링크를 제출합니다. **제페토 팔로우 여부 자체는 봇이 공식적으로 자동 검증하지 않습니다.** 관리자가 프로필을 확인하고 승인/거절 버튼을 눌러야 합니다. 승인하면 봇이 `제페토 인증` 역할을 지급합니다.

## Discord 봇 생성 및 초대

Discord Developer Portal에서 애플리케이션과 Bot을 만든 뒤 토큰을 발급합니다. 토큰은 절대 다른 사람에게 보내거나 공개 저장소에 올리지 마세요.

OAuth2 URL Generator에서 다음 Scope를 선택합니다.
- `bot`
- `applications.commands`

Bot Permissions:
- Manage Roles
- Manage Channels
- View Channels
- Send Messages
- Embed Links
- Read Message History

봇을 서버에 초대한 다음, 서버 설정 → 역할에서 **봇 역할을 `제페토 인증` 역할보다 위로** 올려야 승인 시 역할 지급이 가능합니다. `/olli_setup` 실행 전에 봇 역할에 Manage Roles / Manage Channels 권한이 있어야 합니다.

## GitHub 업로드

1. ZIP을 풀어 폴더 안의 파일 6개를 확인합니다.
2. GitHub 저장소 `olli-factory-bot`의 최상위 화면으로 이동합니다.
3. 기존의 `OLLI_FACTORY_Discord_Bot_Starter` 폴더가 보이면 그 폴더를 열지 말고 저장소 최상위에서 `Add file` → `Upload files`를 선택합니다.
4. 이번 ZIP 안의 파일(`bot.py`, `requirements.txt`, `Procfile`, `railway.json`, `.env.example`, `.gitignore`, `README_KO.md`)을 **최상위에** 업로드하고 `Commit changes`를 누릅니다.
5. 기존 중첩 폴더는 배포에 사용하지 않습니다. 중복 파일이 걱정되면 기존 폴더는 그대로 두어도 됩니다.

## Railway 배포

1. Railway에서 New Project → Deploy from GitHub Repo → `olli-factory-bot` 선택
2. 서비스의 Settings에서 **Root Directory는 비워 둡니다** (저장소 최상위 실행).
3. Variables에 다음을 추가:
   - `DISCORD_TOKEN` = Discord Bot 탭에서 발급받은 토큰
   - `DB_PATH` = `/data/olli_factory.sqlite3`
4. Railway 서비스에 Volume을 추가하고 Mount Path를 `/data`로 설정합니다.
5. Deployments에서 새 배포가 성공했는지 확인합니다.
6. Discord 서버에서 `/olli_setup`을 실행합니다.

## 중요

- Railway에 GitHub 연결을 했다고 봇이 저절로 Discord 서버에 초대되는 것은 아닙니다.
- 토큰은 채팅으로 보내지 마세요. Railway Variables에 직접 입력하세요.
- 인증 신청 채널/검토 채널/에셋 채널을 만들려면 봇에 Manage Channels 권한이 필요합니다.
- Railway 볼륨을 `/data`에 마운트해야 재배포 후에도 신청 DB가 유지됩니다.
- Discord의 역할 순서가 잘못되면 봇이 인증 역할을 지급하지 못합니다.
