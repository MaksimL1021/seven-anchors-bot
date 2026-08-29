# Деплой на сервер (Docker + Caddy, авто-HTTPS)

Схема: `Caddy` (80/443, TLS Let's Encrypt) → `app` (aiogram + FastAPI на :8080).
БД (SQLite) и аудио хранятся в volume'ах и переживают перезапуски.

## 0. Что нужно заранее
- Сервер с Ubuntu 22.04/24.04, root или sudo-доступ по SSH.
- **Домен** (или поддомен), A-запись которого указывает на IP сервера.
- Открытые порты **80** и **443**.
- Токен бота, ключи ЮKassa, аудиофайлы `day_1..day_7.mp3` (день 6 без файла).

## 1. Установить Docker на сервере
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER   # перелогиниться после этой команды
```

## 2. Забрать код
```bash
git clone https://github.com/<owner>/<repo>.git
cd <repo>
```

## 3. Настроить .env
```bash
cp .env.example .env
nano .env
```
Заполнить как минимум:
- `BOT_TOKEN`, `BOT_USERNAME`
- `DOMAIN=bot.example.com`, `PUBLIC_BASE_URL=https://bot.example.com`,
  `WEBAPP_URL=https://bot.example.com/webapp/`
- `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`
- `LINK_TALK`, `LINK_DEMO` (ссылка на демо-сессию)
- Для прода: `PAYMENTS_STUB=false`, `UNLOCK_INTERVAL_MINUTES=0`,
  `UNLOCK_INTERVAL_HOURS=12` (или 24 — согласовать с клиентом)

## 4. Положить аудио
Загрузить файлы в каталог `audio/` (см. `audio/README.md`):
`day_1.mp3 … day_7.mp3` (без `day_6`).

## 5. Запустить
```bash
docker compose up -d --build
docker compose logs -f app     # проверить, что бот запустил polling
```
Caddy сам получит HTTPS-сертификат для `DOMAIN` (нужно, чтобы домен уже
резолвился на сервер и были открыты 80/443).

Проверка: `https://<DOMAIN>/health` → `{"ok":true}`.

## 6. Настроить вебхук ЮKassa
В личном кабинете ЮKassa указать URL уведомлений:
`https://<DOMAIN>/yookassa/webhook` (событие `payment.succeeded`).

## 6.1. ЮKassa с сервера вне РФ (прокси)
ЮKassa API (`api.yookassa.ru`) не принимает соединения с зарубежных IP —
TLS-хендшейк молча дропается, платёж «висит». Если сервер не в РФ, нужно
завернуть **только** трафик ЮKassa через российский прокси.

1. Взять российский прокси (HTTP/SOCKS5), доступный с любого IP:
   `YOOKASSA_PROXY_URL=http://user:pass@ip:port` или `socks5://user:pass@ip:port`.
   Прописать в `.env` и `docker compose up -d app`. Больше ничего не нужно —
   через прокси идёт только SDK ЮKassa (Telegram/aiohttp не затрагивается).
2. Либо поднять свой прокси через VLESS/Reality (сервис `xray` в compose):
   скопировать `xray/config.example.json` → `xray/config.json`, вписать данные
   RU-сервера, задать `YOOKASSA_PROXY_URL=socks5h://xray:10808`.
   ⚠️ Анти-цензурные VPN (Happ/аналоги) часто блокируют датацентровые IP —
   их входной узел может быть недоступен с сервера; нужен именно прокси-провайдер.

## 7. Обновление кода
```bash
git pull
docker compose up -d --build
```

## Полезное
- Логи: `docker compose logs -f app` / `docker compose logs -f caddy`
- Перезапуск: `docker compose restart app`
- Остановка: `docker compose down` (данные в volume'ах сохраняются)
- Бэкап БД: файл `data/app.db`

## Тест перед боевым запуском
Можно временно выставить в `.env` на сервере `PAYMENTS_STUB=true` и
`UNLOCK_INTERVAL_MINUTES=3`, прогнать весь путь (воронка → «оплата» → Mini App
с открытием практик каждые 3 мин), затем вернуть боевые значения и
`docker compose up -d`.
