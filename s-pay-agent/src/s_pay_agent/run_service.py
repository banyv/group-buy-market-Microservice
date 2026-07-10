import uvicorn

from s_pay_agent.core import settings


def main() -> None:
    uvicorn.run(
        "s_pay_agent.service.service:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=False,
    )


if __name__ == "__main__":
    main()

