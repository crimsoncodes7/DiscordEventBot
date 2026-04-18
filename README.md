# Discord Event Bot

A modular Discord bot for hosting games and events. Each game lives in a
single file under `games/` and auto-registers as a slash command — add a new
game by dropping in a new file, no core changes required.

## Currently included games

### `/beat_the_clock`
Chess-clock-style trivia PvP. Every player has a 30-second total clock.
On your turn the clock ticks down while you answer trivia questions; a
correct answer passes the clock to the next player. Run out of time and
you're eliminated. Last player standing wins.

### `/reverse_categories`
Two-team bluffing/listing game. A shared category is revealed (e.g.
"Countries in Europe"). Team A bids a number *N* ("our player can name N
in 30s"). Team B can raise to a higher number or call **BS**. When BS is
called, the challenged team's nominated player has 30 seconds to list
their bid number of items. Make the bid → your team scores; fall short →
the other team scores.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in DISCORD_TOKEN
python bot.py
```

Create the bot at <https://discord.com/developers/applications>, enable the
**Message Content** and **Server Members** intents, invite it to your
server with `applications.commands` + `bot` scopes, and give it permissions
to read & send messages in the channel you want to play in.

Set `DISCORD_GUILD_ID` in `.env` to sync commands instantly to one guild
during development. Leave it blank for a global sync (takes up to an hour
to propagate).

## Adding a new game

1. Create `games/your_game.py`.
2. Subclass `core.game_base.GameModule`:

   ```python
   from core.game_base import GameModule
   import discord

   class YourGame(GameModule):
       name = "your_game"
       description = "One-line blurb shown in Discord."
       slash_command = "your_game"

       async def start(self, interaction: discord.Interaction) -> None:
           await interaction.response.send_message("hello")
   ```

3. Restart the bot. The loader in `core/loader.py` picks it up
   automatically and registers `/your_game`.

Use `self.bot.sessions` (a `SessionManager`) to prevent two games from
running in the same channel at once. `GameSession.data` is a free-form
dict for any per-session state your game needs.

## Project layout

```
bot.py                  # entry point
core/
  game_base.py          # GameModule + GameSession
  loader.py             # auto-discovers games/*.py
  session_manager.py    # per-channel active-game tracking
games/
  beat_the_clock.py
  reverse_categories.py
data/
  trivia_questions.json
  categories.json
```
