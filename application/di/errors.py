class InvalidSignatureError(TypeError):
    """
    В сигнатуре разрешено использовать только классы, соответствующие протоколу клиентов zero.

    Исключением является только первый входной аргумент хендлеров - dto_in.
    """


class ConnectError(SystemExit):
    """
    На этапе подключения клиентов возникла ошибка.
    """


class ConnectTimeoutError(ConnectError):
    """
    Подключение клиента не удалось завершить за заданное время.

    Таймаут регулируется переменной окружения CONNECT_TIMEOUT_SECONDS.
    """


class InitializeDependencyError(SystemExit):
    """
    На этапе инициализации зависимости произошло исключение.
    """
