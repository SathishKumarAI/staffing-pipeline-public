"""`python -m staffing`.

The guard is not decoration. Windows starts `multiprocessing` children with
**spawn**, and uvicorn's `--reload` worker is one: spawn re-imports the parent's
`__main__` in the child, so an unguarded `main()` here ran the whole CLI a second
time, re-entered `cmd_dev`, and started another *reloader* where the app worker
should have been. That is why `staffing dev` looked broken — WatchFiles saw every
save and restarted every time, the banner printed again, and nothing served the
saved code (COD-219). Each save stacked one more reloader: four processes in a
parent-to-child chain after three edits.
"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
