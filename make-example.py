#!/usr/bin/env python3

"""Run ``latexpages.make()`` with example."""

import latexpages


# Support https://docs.python.org/3/library/multiprocessing.html
if __name__ == '__main__':
    latexpages.make('example/latexpages.ini')
