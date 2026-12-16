# Job Search System

Локальная система поиска работы: candidate intake, резюме, vacancy pipeline,
approvals, ручные board operations и отчёты. Основной интерфейс сейчас —
`jss-*` skills; CLI работает без HTTP-сервера. Web UI и Telegram companion
пока не реализованы.

- [Настройка, запуск, logs, команды и recovery](docs/user-guide.md#базовая-настройка).
- [Проверки](docs/user-guide.md#проверка-изменений).
- [Поддержанные capabilities и ограничения scope](docs/capability-coverage.md).
- [Оставшаяся работа Stage 3](docs/stage3-backlog.md).
- [Core smoke](docs/smoke/stage1-smoke-guide.md) и
  [skills smoke](docs/smoke/stage1-skills-smoke-guide.md).

Общие инженерные правила принадлежат [Rulebook](../../RULEBOOK.md),
Python conventions — [CODE_CONVENTIONS.md](../../CODE_CONVENTIONS.md).
Настройки и их значения принадлежат [runtime example](config/runtime.example.toml)
и [project metadata](pyproject.toml).
