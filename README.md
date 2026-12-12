# System1

Arma 3 addon that lets an AI group ask a local decision model what to do next and acts on the answer.

## Problem

Scripted AI groups keep following their waypoints however a fight goes. System1 describes a group's situation in
a line of text, asks a System One compatible model service, such as Laya, whether to `continue`, `retreat`,
`flank` or take `cover`, and gives the group a waypoint for the answer.

## Quickstart

Windows or Linux server (`system1_x64.dll` / `system1_x64.so`), with CBA_A3 loaded.

1. Start the model service on the server:

   ```sh
   docker run -d --name laya -p 127.0.0.1:8000:8000 ghcr.io/darkwanderer/laya:latest
   ```

2. Load `@system1` (the release zip includes both libraries) and CBA.
3. Start the loop on an AI group local to the server:

   ```sqf
   [group this] spawn System1_fnc_makeDecisions;
   ```

   It runs until the whole group is dead, skipping ticks with no known enemies or a request still in flight.
4. Watch the server RPT: each decision is logged with its probabilities and confidence, and `retreat`, `flank`
   and `cover` add a `system1_maneuver` waypoint ahead of the group's own, kept while the same answer repeats and
   removed by `continue`. A group in cover waits there about a minute before resuming its task.

## Documentation

[docs/README.md](docs/README.md)

## Contributing

[docs/guides/development.md](docs/guides/development.md) and [AGENTS.md](AGENTS.md)

## License

[MIT](LICENSE)
