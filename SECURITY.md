# Security

ESD tools is used by many people, some of them on servers shared with
others. It is meant to be safe to run there:

- It never asks for, stores or passes on passwords, keys, tokens or
  passphrases. Data on another machine is read through what you set up
  yourself: a mounted folder, an OPeNDAP address, or an SSH tunnel opened by
  your computer's own `ssh` with your keys in the SSH agent. The tunnel is
  bound to 127.0.0.1 on your computer, so nothing else on the network can
  use it, and it reaches only the data server's port on the remote machine.
- Files it reads (NetCDF, plots, projects, views, themes) are data: nothing
  in them is run as code. The map is drawn by Python code made from its
  settings, so every value from a file is checked (a number in range, one
  of a fixed set of choices, or a quoted string) before it gets there;
  `tests/test_hostile_plot_files.py` tries files built to break out. (An
  exported Python script is code you run yourself, on purpose.)
- It sends nothing about you or your files anywhere. The network is used
  only to download what a map asks for (Natural Earth's coastlines, relief
  and night-lights images) and data at an address you give it.

## Reporting a problem

If you find a way ESD tools could expose files, run code it shouldn't, or
otherwise be misused, please **don't open a public issue**. Report it
privately, through GitHub's **Security › Report a vulnerability** on the
repository: https://github.com/lofverstrom/ESDtools/security/advisories/new

Please include what you did and what happened. You will hear back within a
week; a fix is released as soon as it is ready, and you are credited unless
you would rather not be.

## Versions

Fixes go into the latest release.
