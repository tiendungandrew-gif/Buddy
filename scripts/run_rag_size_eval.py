"""Run the benchmark in the existing backend image without Windows DLL dependencies."""
import argparse
import os
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--prepare-only', action='store_true')
    mode.add_argument('--retrieval-only', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if not os.environ.get('OPENAI_API_KEY'):
        raise SystemExit('OPENAI_API_KEY is required: the benchmark embeds with text-embedding-3-small.')
    def run(*command):
        subprocess.run(command, cwd=root, check=True)
    run('docker', 'info', '--format', '{{.ServerVersion}}')
    image = subprocess.check_output(['docker', 'compose', 'images', '-q', 'backend'],
                                    cwd=root, text=True).strip()
    if not image:
        raise SystemExit('Build the backend image first: docker compose build backend')
    base = ['docker', 'run', '--rm', '--no-healthcheck']
    run(*base, image, 'python', '-c',
        "import scipy.special, langchain_openai; print('Embedding dependencies OK')")
    judge = not args.prepare_only and not args.retrieval_only
    if judge:
        run(*base, image, 'python', '-c',
            "import requests; r=requests.get('http://host.docker.internal:11434/api/tags',timeout=15); "
            "r.raise_for_status(); assert any(m['name']=='llama3.1:latest' for m in r.json()['models']), "
            "'Pull llama3.1:latest first'; print('Ollama connectivity OK')")
    mounted = base + ['--mount', f'type=bind,source={root},target=/workspace', '-w', '/workspace']
    arguments = ['--prepare-only'] if args.prepare_only else ['--judge'] if judge else []
    run(*mounted, '--user', '0', '-e', 'OPENAI_API_KEY',
        '-e', 'OLLAMA_URL=http://host.docker.internal:11434', '-e', 'PYTHONUNBUFFERED=1',
        image, 'python', 'scripts/evaluate_rag_sizes.py', *arguments)
    if judge:
        run(*mounted, image, 'python', 'scripts/evaluate_rag_sizes.py', '--verify-report')
        run(*mounted, image, 'python', '-m', 'scripts.summarize_rag_size_eval')


if __name__ == '__main__':
    main()
