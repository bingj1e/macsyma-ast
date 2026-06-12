"""CLI/demo entrypoint."""

from .api import I


def main() -> None:
    expressions = [
        "3",
        "x^3",
        "1/x",
        "2*x^2",
        "sin(3*x)",
        "exp(2*x+1)",
        "2*x^2 + sin(3*x) - 1",
        "1/(x^8-x^6)",
        "(2*x+1)*exp(x^2+x)",
        "x*sin(3*x)",
    ]

    for expr in expressions:
        integral = I(expr)
        print(f"\u222b({expr}) dx = {integral}")


if __name__ == "__main__":
    main()
