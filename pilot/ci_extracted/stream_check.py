"""Run the shared real streaming check against an extracted runtime cache."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    for name in ('runtime', 'python', 'cache', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--expect-backend', required=True, choices=('cpu', 'cuda', 'metal'))
    args = parser.parse_args()
    runtime, python, cache, output = (getattr(args, name).resolve() for name in ('runtime', 'python', 'cache', 'output'))
    subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(ROOT / 'pilot'),
                    '-p', 'test_pcm_feeder.py'], check=True, timeout=20, cwd=ROOT)
    models = cache / 'models'
    models.mkdir(exist_ok=True)
    script = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
              "from mac_assets import FILES, fetch_one; "
              "fetch_one(Path(sys.argv[2]), 'ggml-tiny.bin', FILES['ggml-tiny.bin'])")
    subprocess.run([str(python), '-E', '-s', '-B', '-c', script, str(runtime / 'scripts'), str(models)],
                   check=True, timeout=300)
    env = os.environ.copy()
    if args.expect_backend == 'cpu':
        env['OBS_LAN_WHISPER_GPU'] = 'cpu'
        env['OBS_LAN_MAC_WHISPER_BACKEND'] = 'cpu'
    command = [sys.executable, '-B', str(ROOT / 'pilot/check_stream_integration.py'),
               '--runtime', str(runtime), '--python', str(python), '--cache', str(cache),
               '--models', str(models), '--model', 'tiny', '--expect-backend', args.expect_backend,
               '--short', str(ROOT / 'pilot/fixtures/integration-short-es.wav'),
               '--long', str(ROOT / 'pilot/fixtures/integration-long-es.wav'), '--output', str(output)]
    subprocess.run(command, check=True, timeout=360, env=env)


if __name__ == '__main__':
    main()
