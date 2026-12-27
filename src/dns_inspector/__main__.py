import sys

if sys.argv[1:2] == ["--write-hosts"]:
    # The helper that saves the Hosts file with administrator rights. It loads nothing else.
    from dns_inspector.platform.hosts_writer import run_helper

    sys.exit(run_helper(sys.argv[2:]))

from dns_inspector.main import main

sys.exit(main())
