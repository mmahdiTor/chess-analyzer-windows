
import chess

from engine.engine_service import EngineService


def main():

    print("Starting Stockfish...")

    try:

        with EngineService(
            threads=2,
            hash_size=128,
        ) as engine:

            print("Stockfish started successfully!")

            board = chess.Board()

            print("\nPosition:")
            print(board)

            print("\nAnalyzing position...")

            results = engine.analyze(
                board,
                depth=15,
                multipv=3,
            )

            print("\nAnalysis Results:")

            for index, result in enumerate(
                results,
                start=1,
            ):

                print(f"\nVariation {index}")

                print(
                    "Best Move:",
                    result["best_move"]
                )

                print(
                    "Evaluation:",
                    result["score"] / 100
                )

                print(
                    "Mate:",
                    result["mate"]
                )

                print(
                    "Depth:",
                    result["depth"]
                )

                print(
                    "Principal Variation:",
                    " ".join(result["pv"])
                )

        print("\nStockfish closed successfully!")

    except Exception as error:

        print("\nERROR:")
        print(error)


if __name__ == "__main__":
    main()
