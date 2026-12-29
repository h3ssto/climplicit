"""A tool with one command needs no subcommand: greet.py Ada --times 2"""

from climplicit import command, tool


@tool("greet")
class Greet:
    """Greet someone."""

    @command(descs={"name": "Who to greet", "times": "How often"}, shorts={"times": "n"})
    def greet(self, name: str, times: int = 1, shout: bool = False):
        line = f"Hello, {name}!"
        for _ in range(times):
            print(line.upper() if shout else line)


if __name__ == "__main__":
    Greet.main()
