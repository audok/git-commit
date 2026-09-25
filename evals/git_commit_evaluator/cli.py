"""Default entry point for the filelist evaluation."""
import sys
from git_commit_evaluator.runner import main as run


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["run"]:
        args = args[1:]
    return run(args)
