# Быстрый запуск (Windows)

Подробная документация на английском лежит в `README.md`. Здесь только шаги для первого запуска и проверки.

## 1. Что установить

- **Docker Desktop**: https://www.docker.com/products/docker-desktop/ . После установки запустите его и дождитесь статуса «Engine running».

## 2. Запуск

Откройте PowerShell в папке проекта (`Personal Finance Tracker`) и выполните:

```powershell
Copy-Item .env.example .env
notepad .env        # замените POSTGRES_PASSWORD на длинный случайный пароль и сохраните
docker compose up --build -d
docker compose exec backend python -m app.cli seed-demo
```

Последняя команда создаёт демо-пользователя `demo@example.com` с выдуманными данными и один раз печатает его пароль.

- Приложение: http://localhost:8080
- Документация API: http://localhost:8000/api/v1/docs

## 3. Проверки

Запустите их и пришлите результат (особенно ошибки):

```powershell
docker compose exec backend pytest
docker compose exec backend ruff check .
docker compose run --rm --no-deps frontend sh -c "echo frontend image built"
```

Проверки фронтенда без Docker (нужен Node.js 22: https://nodejs.org):

```powershell
cd frontend
npm install
npm run typecheck
npm run lint
npm test
npm run build
```

## 4. Остановка

```powershell
docker compose down        # данные сохраняются
docker compose down -v     # удалить и базу данных тоже
```
