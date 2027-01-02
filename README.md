# Keepers

Sort a folder of photos into albums for different people or purposes.

After a trip, a wedding or a school event, there can be thousands of photos, and not everyone wants the same ones. In
Keepers you name your albums, such as Family, Friends and Print, and mark photos in a grid with a click or a drag. A
photo can go in several albums. Keepers then copies each album into its own folder, ready to share.

![The Keepers grid, with photos marked for the Family, Friends and Print albums](docs/grid.jpg)

It runs on your own computer. Photos are not uploaded, and the originals are never changed.

## Quick start

You need Python 3.9 or later. There is nothing else to install.

```bash
git clone https://github.com/akschhn/keepers.git
cd keepers
python3 -m keepers ~/Pictures/"Summer trip" --albums Family Friends Print
```

Then open http://localhost:8000. You can also start it without a folder and choose one on the page. Photos can be in
the folder itself or in subfolders, such as one for each day.

## Marking photos

Select an album, then click photos or drag across them. Click again to remove the mark. **Skip** is for photos that
nobody needs, so you can see what is left to decide. **Skip the rest** skips every undecided photo on screen.
To see what is in an album, click its name in the list on the left.

| Key                 | Action                                                  |
| ------------------- | ------------------------------------------------------- |
| `1` to `6`          | Select an album                                         |
| `A`, `X`, `C`       | Select All (Both with two albums), Skip or Clear        |
| `Shift` click       | Mark every photo since the last click                   |
| Arrow keys, `Enter` | Move between photos, mark a photo                       |
| `Space`             | Open the large view, where the same keys mark the photo |
| `Z`                 | Undo                                                    |

Consecutive shots share a background shade, which makes similar photos easier to compare. Albums can be renamed, added
or removed at any time with **Edit albums**.

## Exporting

**Export albums** copies each album to its own folder and keeps your subfolders inside it. `albums.csv` lists every
copy. Exporting again replaces the earlier copies and leaves any other files alone. To export without opening the page:

```bash
python3 -m keepers ~/Pictures/"Summer trip" --export
```

![The export window, listing each album and its number of photos](docs/export.jpg)

## Where things are kept

Marks, previews and exports are in `data/<folder name>/`, which git ignores. Use `--data` to keep them somewhere else.
Marks are saved after every change, and a photo folder keeps its marks if you move it.

## Privacy

The server accepts connections only from your own computer and refuses requests from other websites. The page loads
nothing from the internet.

## Limits

- Previews use `sips`, which comes with macOS. On other systems the grid loads the full photos, which is slower, and
  HEIC photos may not appear.
- **Browse** uses the macOS folder picker. On other systems, type or paste the folder path.
- There can be up to six albums. Videos and RAW files are not shown.

## Development

```bash
python3 -m unittest discover -s tests
```

| Path                  | Purpose                            |
| --------------------- | ---------------------------------- |
| `keepers/library.py`  | Photos, albums, marks and export   |
| `keepers/previews.py` | Small previews and HEIC conversion |
| `keepers/server.py`   | The local web server               |
| `keepers/web/`        | The page                           |

## Credits

The screenshots use sample photos from [Lorem Picsum](https://picsum.photos), sourced from Unsplash.

## License

[MIT](LICENSE)
