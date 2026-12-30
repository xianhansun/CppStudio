use std::{env, process::Command};
fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-env-changed=PYO3_PYTHON");
    let python = env::var_os("PYO3_PYTHON").unwrap_or_else(|| "python".into());
    let status = Command::new(python)
        .args([
            "-c",
            r#"
import os, pathlib
root = pathlib.Path(os.environ['OUT_DIR'])
with (root/'decode.bin').open('wb') as f:
    for value in range(32768,65536):
        try:
            code = ord(value.to_bytes(2,'big').decode('gbk'))
        except UnicodeDecodeError:
            code = 0
        f.write(code.to_bytes(2,'little'))
with (root/'encode.bin').open('wb') as f:
    for value in range(65536):
        try:
            code = int.from_bytes(chr(value).encode('gbk'),'big')
        except UnicodeEncodeError:
            code = 0
        f.write(code.to_bytes(2,'little'))
"#,
        ])
        .status()
        .expect("Python codec generator");
    assert!(status.success(), "GBK table generation failed");
}
