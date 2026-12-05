from browser import OFF_SCREEN, user_agent, window_args


def test_user_agent_claims_a_normal_chrome_of_the_installed_major_version():
    agent = user_agent("Google Chrome 155.0.8059.40 ")
    assert "Chrome/155.0.0.0" in agent and "Headless" not in agent


def test_hidden_window_is_placed_off_screen():
    assert window_args(visible=False, headless=False) == [OFF_SCREEN]


def test_headless_uses_new_headless_mode_and_a_normal_user_agent():
    args = window_args(visible=False, headless=True)
    assert "--headless=new" in args and any(arg.startswith("--user-agent=Mozilla") for arg in args)
