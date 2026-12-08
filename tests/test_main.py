from fastapi import FastAPI


def test_main_builds_the_app_from_default_settings() -> None:
    import main

    assert isinstance(main.app, FastAPI)
