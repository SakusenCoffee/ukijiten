# Themes, CSS and navbar layout

## Themes

Open **Settings → Themes**. **Main** keeps the standard appearance. The other built-in themes are CSS files in [themes](../themes). Each uses the common [control rules](../themes/controls.css). Switching themes preserves your layout, image choices, dictionary order and other preferences.

| Theme | Appearance |
| --- | --- |
| Main | Standard controls and colors |
| Tavern | Dark wood tones, brass edges and cream text |
| Parchment | Warm paper and dark brown ink |
| Evergreen | Deep green surfaces and light accents |
| Midnight | Cool dark surfaces and pale highlights |

Choose a theme from each dropdown. For example, use **Tavern** for Main, **Parchment** for Dictionary and **Midnight** for Lookup popup. Choose **Match main** in either of the last two dropdowns to follow the main theme. The external Yomitan overlay has its own appearance settings.

## CSS editor

Selecting a theme applies it and loads its CSS. Click a section name beside its dropdown to switch editors. **Main** controls the window, navbar and settings. **Dictionary** covers the search panes, history and entries. **Lookup popup** controls the separate lookup window. Editing a view set to **Match main** creates an independent copy.

1. Edit the CSS or open **CSS examples and shortcuts** and choose a snippet to append it to the active tab.
2. Choose **Apply CSS** or press **Ctrl+Enter**. **Revert edits** discards changes made since you last applied the CSS.
3. Choose **Save as theme**, type a name beside the button and press **✓** or **Enter**. **×** cancels naming and keeps your draft. The new theme appears under **Saved themes** in all three dropdowns. Choosing a saved theme in Main restores the combination. Choosing it for Dictionary or Lookup popup loads just that part.
4. To update a saved theme, save it under the same name and confirm. To delete it, select it and choose **Delete theme**, then **Confirm delete**.

**Extra CSS** keeps the separate window and popup overrides from earlier versions. Enable **Use extra CSS** to apply them after the selected themes. **Replace themes** skips the selected themes and applies only the extra rules over the standard interface.

If a rule hides the controls, focus the main window and press **Ctrl+Alt+0**. This restores Main and disables extra CSS. Saved themes remain available.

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

## Entry color presets

In **Settings → Font and Color**, select **Save color preset** beside **縦書き**. Each swatch shows a gradient of the six entry colors. Ukijiten also remembers which color switches were on. Loading a swatch leaves fonts, sizes, writing direction, images and layout alone.

Click a swatch and choose **Load** or **Delete**. Drag a swatch left or right to change its position, or focus it and press **Alt+Left** or **Alt+Right**. The order is saved automatically.

## Navbar

Open Settings from the navbar. If Settings is in a split pane, choose **Modify navbar** to enter full-page Settings. Click the pencil to begin editing.

- Drop a button beside another to keep them together. Drop it in a gap to save its center as a fraction of the navbar width. On narrow windows the controls move together to avoid overlap.
- Drag **|**, **…** or **Aa** from the settings row to add a divider, a tools menu or a text label. Each can be added more than once. Drop a button onto **…** to put it in that menu. Right-click **…** to choose which side it hides. Dividers separate menu groups.
- Right-click a button on the navbar to change its design or mirroring. Built-in buttons keep their actions. Choose an alternate symbol or an uploaded image. Moving a button to **Disabled buttons** restores its last built-in design. Right-click a divider to choose a different line, ornament or blank space.
- Use **+** to import a custom icon. Click it in the settings row to choose an action, set mirroring or remove it. Right-click it there to replace the image. On the navbar, right-click a custom icon or text label and choose **Function** to change its action. The terminal action runs a local shell command when clicked. Only assign commands you understand.
- Choose **Highlight when active** below **Mirror on** to control the selected appearance of each button. Toggle actions follow the actual switch state. Page shortcuts follow the open page.
- Finish with the checkmark. **×** discards the layout edit. Uploaded icons remain in the library.

### Navbar colors

Click the palette beside **×** in edit mode. The picker stays open below the strip. Select a cell or drag across a range. The hex field shows the saved color or a base shade from the button’s theme gradient. The first swatches come from the active theme, including custom button colors.

Choose a swatch, adjust the sliders or enter a hexadecimal color. Use the small checkmark to accept a color or **Use theme** to clear the selected range. **Apply** saves the current colors, including the preview, and leaves the editor open. Applied colors survive canceling a layout edit. **Undo** still works after Apply and leaves button order intact.

**Grid** divides a standard button width into one, two, three or four cells. Wide labels span multiple units. You can paint empty cells before dragging a button onto them. **Blend** smooths transitions only within the selected range. Select a smaller range and turn Blend off to separate it from its neighbors. **Reset colors** restores the theme across the strip.

To preview alternate Settings and Stats layouts without changing any preferences, run `python tools/design_preview.py`.
