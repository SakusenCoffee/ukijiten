# Themes, CSS and navbar layout

## Themes

Open **Settings → Themes**. **Main** keeps the standard appearance. The other built-in themes are CSS files in [themes](../themes). Each uses the common [control rules](../themes/controls.css). Switching themes preserves your layout, image choices, dictionary order and other preferences.

| Theme | Appearance |
| --- | --- |
| Main | Standard controls and colors |
| Tavern | Dark wood tones, brass edges and cream text |
| Book | Black ink, textured paper and an illustrated book cover and binding |
| Parchment | Warm paper and dark brown ink |
| Evergreen | Deep green surfaces and light accents |
| Midnight | Cool dark surfaces and pale highlights |

Choose a theme from each dropdown. For example, use **Tavern** for Main, **Parchment** for Dictionary and **Midnight** for Lookup popup. Use **Match main** for Dictionary and **Match dictionary** for Lookup popup to link all three. The external Yomitan overlay has its own appearance settings.

## Pane color and borders

Each theme has a pane color. Changing themes preserves the opacity set under **Settings → Main pane**. At 0% the tint is invisible. The image and avatar settings are independent.

**Border** is off initially for Main and on for other themes. The app remembers changes for each theme. The border takes up space inside the window so the controls, entries and scrollbars stay inside its edges.

- The four edge buttons toggle top, right, bottom and left. **Main pane → Radius** and the corner buttons shape the pane and its border together.
- **Glow** uses the border color along enabled edges. Choose **Inward** (default), **Outward** or **Both** and adjust **Intensity** from 0 to 100%. An outward glow reserves a small transparent margin inside the window so the light fades out before it reaches the window edge. The margin stays fixed as you move the slider.
- **Match sides** gives the enabled edges one width and color. Turn it off to adjust individual widths, choose local images and crop or resize them. Use **Fill** to cover an edge, **Stretch** to fit the whole image or **Tile** to repeat it. The eye hides the image without removing it.
- **Reset border** restores the current theme's border defaults. It keeps the pane color and opacity.
- **Book** draws a page edge and binding on the main pane. The binding follows the avatar when you swap sides. The side pane keeps its own image, color, opacity and corners.

## Animation

Open **Settings → Main pane → Animation** below the border controls. Choose **Falling snow**, **Sakura petals**, **Rain** or **Thunderstorm**. The effects are silent and start off. They appear above the background image, text and controls even at 100% background opacity. You can still select, click and drag through them. Changing the theme or turning the border off leaves the animation unchanged.

- **Sakura petals** scatters a few small petals across the window.
- **Thunderstorm** adds heavier rain and brief white lightning at irregular intervals. Choose **Rain** for rain without flashes.
- **Choose image…** loads a local GIF, animated WebP or APNG. Still images work too. The file selector lists the formats available on your system. Images fill the selected panes and keep their proportions. Transparent images leave the text underneath visible.
- **Choose folder…** rotates through supported images in filename order. Change **Interval (s)** to set the time for each file. The eye switches a source on or off. **×** forgets the selection and leaves the original files in place.
- **Include side pane** extends the same effect across the avatar. **Except when faded** hides it on both panes when the main pane fades. Both options start on. Turn the latter off to keep the effect on a visible avatar while the dictionary is faded.
- Adjust **Opacity** to keep entries readable. Select **Off** to stop the effect. Playback also stops when the window is minimized or closed to the tray.

## CSS editor

Right-click an entry, field or control without a dedicated menu to use **Copy CSS selector** or **Copy CSS rule**. The rule includes the selected element’s current text and border styles.

Selecting a theme applies it and loads its CSS. Click a section name beside its dropdown to switch editors. **Main** controls the window, navbar and settings. **Dictionary** covers the search panes, history and entries. **Lookup popup** controls the separate lookup window. Editing a view set to **Match main** creates an independent copy.

1. Edit the CSS. The editor enables **Apply CSS**, **Save as theme** and **Revert edits** while there are unapplied changes.
2. To use the edits without naming a theme, choose **Apply CSS** or press **Ctrl+Enter**. **Revert edits** discards changes made since the last application.
3. To keep the edits as a reusable theme, choose **Save as theme** before applying, type a name and press **✓** or **Enter**. **×** cancels naming and keeps your draft. The new theme appears under **Saved themes** in all three dropdowns. Choosing a saved theme in Main restores the combination. Choosing it for Dictionary or Lookup popup loads just that part.
4. To update a saved theme, save it under the same name and confirm. To delete it, select it and choose **Delete theme**, then **Confirm delete**.

**Extra CSS** keeps the separate window and popup overrides from earlier versions. Enable **Use extra CSS** to apply them after the selected themes. **Replace themes** skips the selected themes and applies only the extra rules over the standard interface.

If CSS or an opaque animation hides the controls, focus the main window and press **Ctrl+Alt+0**. This restores Main and disables extra CSS and animation. Saved themes and chosen animation files remain available.

The editor accepts CSS, including variables, media queries, container queries, pseudo-elements and keyframes supported by Qt WebEngine. Each editor accepts up to 1 MiB. Use trusted stylesheets, particularly when they include external URLs. Scripts and native commands are separate from the CSS editor.

### Main window and dictionary examples

```css
.panel {
  background: radial-gradient(80% 100% at 8% 10%, #26394b, transparent),
              linear-gradient(112deg, #121822, #231b2b);
}

#toolbar button:focus-visible {
  outline: 2px solid #f4c2e0;
  outline-offset: 1px;
}

.entry .definition {
  line-height: 1.9;
}

@media (max-width: 640px) {
  .entry .definition {
    line-height: 1.6;
  }
}
```

### Lookup popup example

```css
#content article {
  border-inline-start: 2px solid #96cdb2;
  padding-inline-start: 0.8em;
}

#content .word-buttons .word-button {
  color: #96cdb2;
}
```

### Image overrides

Enter local file URLs in the **Main** editor and choose **Apply CSS**. Remove the rule and apply again to return to the configured images. A hidden side pane stays hidden until you enable it.

```css
:root {
  --dictionary-image: url("file:///path/to/background.jpg");
  --avatar-image: url("file:///path/to/avatar.png");
  --avatar-fit: contain;
  --avatar-opacity: 90%;
  --avatar-x: 0%;
  --avatar-y: 0%;
  --avatar-radius: 22px;
  --avatar-blur: 0px;
  --avatar-mirror-x: false;
  --avatar-mirror-y: false;
  --avatar-background-color: #243955;
  --avatar-background-opacity: 15%;
}
```

Use `contain` or `cover` for the fit, percentages between −100 and 100 for offsets, and a six-digit hex color for the native pane. The avatar accepts local PNG, JPEG, GIF, WebP and BMP images. Presets store file references. If you move the referenced image, update its path in the preset.

The Dictionary theme also styles the search history panel. Edit `.search-history-headword` and `.search-history-term` to change its two columns separately.

## Popup appearance

Open **Dictionaries → Popup settings → Appearance**. The popup follows the dictionary theme and pane background by default. Choose a separate lookup theme or turn off **Match dictionary background** to use the popup’s own color, opacity, image dimming and blur. Any earlier custom values are retained. At 100% image dimming the image is hidden. Turn off **Match main blur** to adjust blur independently. The preview shows a sample entry using the current appearance.

## Entry color presets

Tavern, Book, Midnight, Parchment and Evergreen include colors for headwords, readings, definitions, examples, frequencies and pitch. Select **Theme colors** to switch between these and your personal overrides. Editing a color or loading a preset activates personal overrides. The CSS variables starting with `--ui-entry-` set each theme's entry colors for light and dark backgrounds.

In **Settings → Font and Color**, select **Save color preset** beside **Vertical**. Each swatch shows a gradient of the six entry colors. Ukijiten also remembers which color switches were on. Loading a swatch leaves fonts, sizes, writing direction, images and layout alone.

Click a swatch and choose **Load** or **Delete**. Drag a swatch left or right to change its position, or focus it and press **Alt+Left** or **Alt+Right**. The order is saved automatically.

## Navbar

Open Settings from the navbar. If Settings is in a split pane, choose **Modify navbar** to enter full-page Settings. The pencil opens layout editing. The palette to its left opens layout editing with the color strip visible.

- Drop a button beside another to keep them together. Drop it in a gap to save its center as a fraction of the navbar width. On narrow windows the controls move together to avoid overlap.
- Drag **|**, **…** or **Aa** from the settings row to add a divider, a tools menu or a text label. Each can be added more than once. Drop a button directly onto **…** or a custom **More tools** button to add it to that menu. In the editor, a dashed outline and a crossed-out eye mark hidden buttons. Drop onto the left or right half of a marked button to insert before or after it. Drag a marked button out to show it again. **Hide to the** sets the side where the group opens. Other buttons move aside while keeping their assigned colors. If the group cannot fit on one line, it opens below the navbar. The `<<`, `<`, `>` and `>>` designs change the symbol independently of the direction.
- Right-click a button on the navbar to change its design or mirroring. Built-in buttons keep their actions. Choose an alternate symbol or an uploaded image. For example, right-click the mining pickaxe and select **Game controller**. Moving a button to **Disabled buttons** restores its last built-in design. Right-click a divider to choose a different line, ornament or blank space.
- Use **+** to import a custom icon. Click it in the settings row to choose an action, set mirroring or remove it. Right-click it there to replace the image. On the navbar, right-click a custom icon or text label and choose **Function** to change its action. The terminal action runs a local shell command when clicked. On Linux, a bare shell name such as `bash` opens a terminal. A command such as `bash "$HOME/example.sh"` runs in your home directory without opening a terminal. Only assign commands you understand.
- **Ignore color** removes the button background and keeps transparent parts of the icon visible. The symbol beside **Function** shows its current action.
- **Highlight when active** is on by default. Choose **Full**, **Border** or **Bottom** for that button. Toggle actions follow the actual switch state. Page shortcuts follow the open page.
- Finish with the checkmark. **×** discards the layout edit. Uploaded icons remain in the library.

### Navbar colors

Click the palette to open or close the color strip. The picker stays open below the strip. Select a cell or drag across a range. The hex field shows the saved color or a base shade from the button’s theme gradient. The first swatches come from the active theme, including custom button colors.

Choose a swatch, adjust the sliders or enter a hexadecimal color. Use the small checkmark to accept a color or **Clear color** to restore the selected cells to their theme colors. **Apply** saves the current colors, including the preview, and leaves the editor open. Applied colors survive canceling a layout edit. **Undo** still works after Apply and leaves button order intact.

**Grid** divides a standard button width into one, two, three or four cells. Wide labels span multiple units. You can paint empty cells before dragging a button onto them. **Blend** smooths transitions only within the selected range. Select a smaller range and turn Blend off to separate it from its neighbors. **Reset all cells** restores the theme across the strip.

Select **Highlight color** to use the same picker for active buttons. **Clear color** restores the theme highlight. **Set default highlight** applies **Full**, **Border** or **Bottom** across the navbar, including buttons you add later. The default is **Border**. You can still right-click an individual button to change its style.

To preview alternate Settings and Stats layouts without changing any preferences, run `python tools/design_preview.py`.
