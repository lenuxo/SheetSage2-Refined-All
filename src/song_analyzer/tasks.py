TASK_HELP = {
    "chords": "和弦、调性与节拍",
    "genres": "曲风评分",
    "melody": "主旋律音符",
    "beats": "节拍、速度与拍号",
    "keys": "调性与节拍",
    "sections": "曲式结构与节拍",
}
TASKS = set(TASK_HELP)


def expand(tasks):
    tasks = set(tasks)
    if "chords" in tasks:
        tasks.add("keys")
    if tasks & {"keys", "sections"}:
        tasks.add("beats")
    return tasks
