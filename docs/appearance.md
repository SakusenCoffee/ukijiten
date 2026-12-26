# Themes and navbar layout

## Themes

Open **Settings → Themes**. **Default** keeps the standard appearance. The other built-in themes are CSS files in [themes](../themes). Each uses the common [control rules](../themes/controls.css). Switching themes preserves your layout, image choices, dictionary order and other preferences.

| Theme | Appearance |
| --- | --- |
| Default | Standard controls and colors |
| Tavern | Dark wood tones, brass edges and cream text |
| Book | Black ink, textured paper and an illustrated book cover and binding |
| Parchment | Warm paper and dark brown ink |
| Evergreen | Deep green surfaces and light accents |
| Midnight | Cool dark surfaces and pale highlights |
| Windows XP | Blue Luna title bar, ivory dialogs, raised buttons and tabbed settings |

Choose a theme from each dropdown. For example, use **Tavern** for App, **Parchment** for Dictionary and **Midnight** for UkiYomi. Use **Match app** for Dictionary and **Match dictionary** for UkiYomi to link all three. The external Yomitan overlay has its own appearance settings.

Select **Windows XP** under **App** for a working title bar. Drag it to move the window, double-click it to maximize or restore, or use the three buttons on the right. Split panes share that title bar. The XP frame has square lower corners and rounds the top corners up to 8 px. For a solid desktop look, use 100% dictionary pane opacity in **Main pane**.

![Windows XP theme with a Japanese lookup and Settings side by side](screenshots/windows-xp.png)

## Pane color and borders

Each theme has a pane color. Changing themes preserves the opacity set under **Settings → Main pane**. At 0% the tint is invisible. The image and avatar settings are independent.

**Settings → Themes → Border** is off initially for Default and on for other themes. The app remembers changes for each theme. The border takes up space inside the window so the controls, entries and scrollbars stay inside its edges.

- The four edge buttons toggle top, right, bottom and left. **Main pane → Radius** and the corner buttons shape the pane and its border together.
- **Glow** uses the border color along enabled edges. Choose **Inward** (default), **Outward** or **Both** and adjust **Intensity** from 0 to 100%. An outward glow reserves a small transparent margin inside the window so the light fades out before it reaches the window edge. The margin stays fixed as you move the slider.
- **Match sides** gives the enabled edges one width and color. Turn it off to adjust individual widths, choose local images and crop or resize them. Use **Fill** to cover an edge, **Stretch** to fit the whole image or **Tile** to repeat it. The eye hides the image without removing it.
- **Reset border** restores the current theme's border defaults. It keeps the pane color and opacity.
- **Book** draws a page edge and binding on the main pane. The binding follows the avatar when you swap sides. The side pane keeps its own image, color, opacity and corners.

## Animation

Open **Settings → Themes → Animation** above the border controls. Choose **Falling snow**, **Sakura petals**, **Rain** or **Thunderstorm**. The effects are silent and start off. They appear above the background image, text and controls even at 100% background opacity. You can still select, click and drag through them. Changing the theme or turning the border off leaves the animation unchanged.

- **Sakura petals** scatters a few small petals across the window.
- **Thunderstorm** adds heavier rain and brief white lightning at irregular intervals. Choose **Rain** for rain without flashes.
- **Choose image…** loads a local GIF, animated WebP or APNG. Still images work too. The file selector lists the formats available on your system. Images fill the selected panes and keep their proportions. Transparent images leave the text underneath visible.
- **Choose folder…** rotates through supported images in filename order. Change **Interval (s)** to set the time for each file. The eye switches a source on or off. **×** forgets the selection and leaves the original files in place.
- **Include side pane** extends the same effect across the avatar. **Except when faded** hides it on both panes when the main pane fades. Both options start on. Turn the latter off to keep the effect on a visible avatar while the dictionary is faded.
- Adjust **Opacity** to keep entries readable. Select **Off** to stop the effect. Playback also stops when the window is minimized or closed to the tray.

Previously saved themes remain available in the dropdowns. To remove one, select it under **App**, choose **Delete theme** and confirm. **Ctrl+Alt+0** returns to Default and switches off the animation while keeping saved themes and image files.

## Popup appearance

Open **Dictionaries → UkiYomi → Appearance**. The popup follows the dictionary theme and pane background by default. Choose a separate lookup theme or turn off **Match dictionary background** to use the popup’s own color, opacity, image dimming and blur. Any earlier custom values are retained. At 100% image dimming the image is hidden. Turn off **Match main blur** to adjust blur independently. The preview shows a sample entry using the current appearance.

## Entry color presets

Tavern, Book, Midnight, Parchment, Evergreen and Windows XP include colors for headwords, readings, definitions, examples, frequencies and pitch. Choosing a new dictionary theme shows its six colors beside the preview. The swatches follow the preview's light or dark contrast. Switching the UkiYomi theme alone leaves these swatches unchanged.

Select **Theme colors** to switch between the theme and your saved personal overrides. Editing a color or loading a preset activates personal overrides. Canceling a color edit restores the original palette. Saving a preset while theme colors are active captures the six colors on display.

In **Settings → Dictionary entry**, select **Save color preset** beside **Vertical**. Each swatch shows a gradient of the six entry colors. Ukijiten also remembers which color switches were on. Loading a swatch leaves fonts, sizes, writing direction, images and layout alone.

Click a swatch and choose **Load** or **Delete**. Drag a swatch left or right to change its position, or focus it and press **Alt+Left** or **Alt+Right**. The order is saved automatically.

## Navbar

Open Settings from the navbar. If Settings is in a split pane, choose **Modify navbar** to enter full-page Settings. The pencil opens layout editing. The palette to its left opens layout editing with the color strip visible. Drag a button below the strip to return it to the settings row.

- Drop a button beside another to keep them together. Drop it in a gap to save its center as a fraction of the navbar width. On narrow windows the controls move together to avoid overlap.
- Drag **|**, **…** or **Aa** from the settings row to add a divider, a tools menu or a text label. Each can be added more than once. Drop a button directly onto **…** or a custom **More tools** button to add it to that menu. In the editor, a dashed outline and a crossed-out eye mark hidden buttons. Drop onto the left or right half of a marked button to insert before or after it. Drag a marked button out to show it again. **Hide to the** sets the side where the group opens. Other buttons move aside while keeping their assigned colors. If the group cannot fit on one line, it opens below the navbar. The `<<`, `<`, `>` and `>>` designs change the symbol independently of the direction.
- Right-click a button on the navbar to change its design or mirroring. Built-in buttons keep their actions. Choose an alternate symbol or an uploaded image. For example, right-click the mining pickaxe and select **Game controller**. Moving a button to **Disabled buttons** restores its last built-in design. Right-click a divider to choose a different line, ornament or blank space.
- Use **+** to import a custom icon. Animated GIFs play in the settings row and on the navbar. Cropping, resizing and mirroring apply to every frame.
- Click a custom icon in the settings row to set its action and mirroring. Right-click it and choose **Change** to replace the image in place or **Remove** to delete the app’s copy. Your original file stays untouched. If an older version saved a GIF as a still image, use **Change** to select the GIF again.
- On the navbar, right-click a custom icon or text label and choose **Function** to change its action. The terminal action runs a local shell command when clicked. On Linux, a bare shell name such as `bash` opens a terminal. A command such as `bash "$HOME/example.sh"` runs in your home directory without opening a terminal. Only assign commands you understand.
- **Ignore color** removes the button background and keeps transparent parts of the icon visible. The symbol beside **Function** shows its current action.
- **Highlight when active** is on by default. Choose **Full**, **Border** or **Bottom** for that button. Toggle actions follow the actual switch state. Page shortcuts follow the open page.
- Finish with the checkmark. **×** discards the layout edit. Uploaded icons remain in the library.

### Navbar colors

Click the palette to open or close the color strip. The picker stays open below the strip. Select a cell or drag across a range. The hex field shows the saved color or a base shade from the button’s theme gradient. The picker lists theme colors and standard swatches first, followed by colors used on the strip from left to right and the highlight color. Each color appears once.

Choose a swatch, enter a six-digit hex color or click in the rainbow. Move across the rainbow to change hue and down to soften the color. Use the vertical strip to adjust brightness. The arrow keys work in either area. **Clear color** restores the theme color and clears the hex field.

Changes save automatically, even if you cancel a layout edit. **Undo** remembers the last 60 color, highlight, blend and grid changes across restarts. A drag counts as one change. Undoing colors leaves button positions and actions alone.

![Inline navbar color picker in the Windows XP theme with the highlight color selected](screenshots/navbar-color-picker.png)

**Grid** divides a standard button width into one, two, three or four cells. Wide labels span multiple units. You can paint empty cells before dragging a button onto them. **Blend** smooths transitions only within the selected range. Select a smaller range and turn Blend off to separate it from its neighbors. **Reset all cells** restores the theme across the strip.

When you resize the window, color cells stay aligned with their buttons. The empty spaces between button groups grow or shrink with the window.

Select **Highlight color** to load the current accent in the hex field. Changing it updates active buttons, switches and selection outlines across the app. **Clear color** restores the theme highlight. **Set default highlight** applies **Full**, **Border** or **Bottom** across the navbar, including buttons you add later. The default is **Border**. You can still right-click an individual button to change its style.

To preview alternate Settings and Profile layouts without changing any preferences, run `python tools/design_preview.py`.
