"""The speech models a person can choose between, by name (#506).

Apart from ``transcribe``, so that naming them does not load Whisper.
"""

DEFAULT_MODEL = "base.en"

# Each model with the number format it runs in. The multilingual ones run in int8, as
# they were tested: on a CPU, large-v3-turbo is otherwise slower and takes far more
# memory. base.en stays as it always ran.
MODELS = {
    "base.en": "default",
    "base": "int8",
    "small": "int8",
    "large-v3-turbo": "int8",
}
