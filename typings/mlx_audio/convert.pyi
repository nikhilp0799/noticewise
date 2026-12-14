# Minimal type stubs for mlx_audio.convert 0.6.10, covering only what noticewise uses.
def convert(
    hf_path: str,
    mlx_path: str = "mlx_model",
    quantize: bool = False,
    q_group_size: int | None = None,
    q_bits: int | None = None,
    dtype: str | None = None,
    upload_repo: str | None = None,
    revision: str | None = None,
) -> None: ...
