#!/bin/sh
# Ghost Shell · Chat Accounts — установка «сервера» на Linux (старый ноутбук, мини-ПК, VPS).
#   curl -fsSL https://raw.githubusercontent.com/botsystemtioxsit/launcher/main/Tools/ChatAccounts/install-server.sh | sh
# Ставит файлы в ~/ghost-chat-accounts, окружение Python с telethon и службу, которая стартует вместе с системой
# и сама перезапускается. Права администратора нужны только для двух необязательных вещей (см. конец).
set -eu
BASE="${GS_CA_BASE:-https://raw.githubusercontent.com/botsystemtioxsit/launcher/main/Tools/ChatAccounts}"
DIR="${GS_CA_HOME:-$HOME/ghost-chat-accounts}"
command -v python3 >/dev/null 2>&1 || { echo "Нужен Python 3 (sudo apt install python3 python3-venv)."; exit 1; }
mkdir -p "$DIR" && cd "$DIR"
for f in server.py engine.py rules.py store.py version.py picture.py board.py bundle.py; do
  curl -fsSL -o "$f.new" "$BASE/$f" && mv "$f.new" "$f" || { echo "Не скачался файл $f"; exit 1; }
done
mkdir -p assets
for f in ghost.png wordmark.png; do
  curl -fsSL -o "assets/$f.new" "$BASE/assets/$f" && mv "assets/$f.new" "assets/$f" || { echo "Не скачался файл assets/$f"; exit 1; }
done
if [ ! -x venv/bin/python ]; then
  python3 -m venv venv || { echo "Не создалось окружение. Попробуйте: sudo apt install python3-venv"; exit 1; }
fi
venv/bin/pip install -q --disable-pip-version-check "telethon==1.45.0" "py-tgcalls==3.0.1" "pillow==11.1.0"
command -v ffmpeg >/dev/null 2>&1 || echo "Для записи видеочата нужен ffmpeg: sudo apt install ffmpeg"
cat > ghost-chat-accounts <<EOS
#!/bin/sh
cd "$DIR" && exec venv/bin/python server.py "\$@"
EOS
chmod +x ghost-chat-accounts
if command -v systemctl >/dev/null 2>&1 && [ "${GS_CA_NO_SERVICE:-0}" != "1" ]; then
  U="$HOME/.config/systemd/user"; mkdir -p "$U"
  cat > "$U/ghost-chat-accounts.service" <<EOS
[Unit]
Description=Ghost Shell Chat Accounts
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=$DIR/venv/bin/python $DIR/server.py run
WorkingDirectory=$DIR
Restart=always
RestartSec=15

[Install]
WantedBy=default.target
EOS
  systemctl --user daemon-reload 2>/dev/null && systemctl --user enable --now ghost-chat-accounts.service 2>/dev/null \
    && echo "Служба включена: она стартует сама и перезапускается после сбоев." \
    || echo "Служба не включилась (нет сеанса systemd у этого пользователя) — запускайте вручную: $DIR/ghost-chat-accounts run"
fi
cat <<EOS

Готово. Дальше:
  1) добавить аккаунт Telegram:    $DIR/ghost-chat-accounts add основной
  2) положить скрипт:              $DIR/ghost-chat-accounts import файл.json   (скрипт из окна программы) или  import файл.gsbundle  (перенос входов и скриптов с другого устройства — тогда пункт 1 не нужен)
  3) посмотреть журнал:            $DIR/ghost-chat-accounts status      (или: journalctl --user -u ghost-chat-accounts -f)
  Скрипты подхватываются сами в течение 10 секунд после изменения.

Чтобы служба работала и когда вы не вошли в систему, один раз выполните (нужен пароль администратора):
  sudo loginctl enable-linger ${USER:-$(id -un)}
Ноутбуку не давать засыпать при закрытой крышке: в /etc/systemd/logind.conf поставить HandleLidSwitch=ignore (и sudo systemctl restart systemd-logind).
EOS
