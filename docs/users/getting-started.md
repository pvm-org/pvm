[User guide](README.md) · [Installation](installation.md)

# Record two drafts and open the first

An invitation goes out on Friday. Then the date moves to Saturday. By the end of this example you'll have both drafts open side by side, with Saturday still in your working folder.

## 1. Start in a new folder

After [installing PVM](installation.md), open Terminal. Run each block in the same window. If a command fails, stop before continuing. The example writes a file called `Invitation.txt`, so use a fresh folder.

```sh
mkdir "$HOME/PVM practice" && cd "$HOME/PVM practice" && pvm init
```

If that folder already exists, choose a new name in both places. PVM should report `Initialized` and no recorded versions. The first branch, `main`, is where your snapshots will go.

## 2. Record Friday's invitation

The first command writes a short text file. In your own projects, you'd save a document in your usual app and pause editing while PVM runs.

```sh
printf 'Friday\n' > Invitation.txt
pvm status
pvm record --description "Original invitation"
pvm name "First draft" --from main
```

The description is a note in history. The name `First draft` gives you a permanent way to refer to this snapshot until you rename or remove the name.

## 3. Change the date

```sh
printf 'Saturday\n' > Invitation.txt
pvm compare
```

Look for `-Friday` and `+Saturday`. The minus line shows the recorded wording and the plus line shows the saved edit. Record the change.

```sh
pvm record --description "Moved to Saturday"
pvm history
```

The newest snapshot comes first. `main` now points to Saturday. `First draft` still points to Friday.

## 4. Read both copies

```sh
pvm copy --from "First draft" --to "../Original invitation"
cat "../Original invitation/Invitation.txt" Invitation.txt
```

You should see two lines.

```text
Friday
Saturday
```

In Finder, open your home folder. You'll see **Original invitation** and **PVM practice** side by side. Open either file in your usual text editor. The copy has ordinary files and no history. Your working folder still has both snapshots.

Next, [restore Friday's wording](recovery.md) or [start using your own files](everyday-use.md).
