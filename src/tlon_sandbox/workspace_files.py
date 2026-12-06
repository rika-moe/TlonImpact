import sys

if sys.platform == "win32":
    from tlon_sandbox.workspace_files_windows import WorkspaceFiles as WorkspaceFiles
else:
    from tlon_sandbox.workspace_files_posix import WorkspaceFiles as WorkspaceFiles
