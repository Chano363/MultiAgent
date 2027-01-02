"""Print the top entries of a cProfile dump (tottime and cumulative)."""
import argparse
import pstats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('profile')
    parser.add_argument('--top', type=int, default=35)
    args = parser.parse_args()
    stats = pstats.Stats(args.profile)
    stats.sort_stats('tottime').print_stats(args.top)
    stats.sort_stats('cumulative').print_stats(args.top)


if __name__ == '__main__':
    main()
