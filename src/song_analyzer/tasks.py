TASK_HELP = {
    "chords": "Extract chords, keys and beats",
    "genres": "Score musical genres",
    "melody": "Extract melody notes",
    "beats": "Detect beats, tempo and meter",
    "keys": "Detect keys and beats",
    "sections": "Identify song sections and beats",
}
TASKS = set(TASK_HELP)


def expand(tasks):
    tasks = set(tasks)
    if "chords" in tasks:
        tasks.add("keys")
    if tasks & {"keys", "sections"}:
        tasks.add("beats")
    return tasks
