# Launch the RomHactor native player directly for a project
param([string]$Project = ".\projects")
$ErrorActionPreference = "Stop"
py -3 romhactor_player_entry.py $Project
