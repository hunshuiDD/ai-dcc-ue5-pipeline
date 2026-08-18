"""User-facing DeepSeek Responses API entry point for validation reports."""

from .openai_responses import (
    ProviderConfigurationError,
    ProviderRequestError,
    explain_with_deepseek,
    generate_manual_with_deepseek,
    main,
)

__all__ = [
    "ProviderConfigurationError",
    "ProviderRequestError",
    "explain_with_deepseek",
    "generate_manual_with_deepseek",
    "main",
]


if __name__ == "__main__":
    raise SystemExit(main())
