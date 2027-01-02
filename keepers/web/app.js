(() => {
  'use strict';

  const KEPT = Symbol('all kept photos'); // shown like a folder in the list
  const MAX_UNDO = 300;
  const TILE_SIZE = 'keepers-tile-size'; // name of the saved setting

  // A photo's mark is a list of album ids, [] for a skipped photo, or null while it is undecided.
  const library = { root: null, export: '', albums: [], photos: [], canBrowse: false, maxAlbums: 6 };
  const view = {
    folder: null,
    filter: 'all',
    brush: null,
    photos: [],
    tiles: [],
    tileOf: new Map(),
    large: 0,
    hovered: null,
  };
  const undoSteps = [];

  const $ = id => document.getElementById(id);

  // Names of files and albums only ever enter the page as text, never as HTML.
  function element(tag, { aria = {}, style = {}, ...properties } = {}, ...children) {
    const node = Object.assign(document.createElement(tag), properties);
    Object.assign(node.style, style);
    for (const [name, value] of Object.entries(aria)) node.setAttribute(`aria-${name}`, value);
    node.append(...children.filter(child => child !== null));
    return node;
  }
  const button = (properties, ...children) => element('button', { type: 'button', ...properties }, ...children);
  const swatch = index => element('span', { className: `swatch album-${index + 1}` });
  const plural = (count, word) => `${count.toLocaleString()} ${word}${count === 1 ? '' : 's'}`;

  let messageTimer;
  function showMessage(text) {
    $('message').textContent = text;
    $('message').hidden = false;
    clearTimeout(messageTimer);
    messageTimer = setTimeout(() => ($('message').hidden = true), 4000);
  }

  async function request(path, body) {
    const response = await fetch(path, body && { method: 'POST', body: JSON.stringify(body) });
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.error);
    return answer;
  }

  // Marks

  const isKept = photo => photo.mark !== null && photo.mark.length > 0;
  const isSkipped = photo => photo.mark !== null && photo.mark.length === 0;
  const isUndecided = photo => photo.mark === null;
  const isIn = id => photo => photo.mark !== null && photo.mark.includes(id);
  const albumIds = () => library.albums.map(album => album.id);

  const isInEvery = photo => isKept(photo) && photo.mark.length === library.albums.length;

  function brushes() {
    const albums = library.albums.map(({ id, name }, index) => ({
      key: String(index + 1),
      name,
      className: `album-${index + 1}`,
      isOn: isIn(id),
      add: mark => albumIds().filter(other => other === id || (mark || []).includes(other)),
      remove: mark => {
        const rest = mark.filter(other => other !== id);
        return rest.length ? rest : null;
      },
    }));
    const all = {
      key: 'A',
      name: library.albums.length === 2 ? 'Both' : 'All',
      isOn: isInEvery,
      add: albumIds,
      remove: () => null,
    };
    const skip = { key: 'X', name: 'Skip', isOn: isSkipped, add: () => [], remove: () => null };
    const clear = { key: 'C', name: 'Clear', isOn: () => false, add: () => null };
    return [...albums, ...(albums.length > 1 ? [all] : []), skip, clear];
  }
  const brushFor = key => brushes().find(brush => brush.key === key.toUpperCase());

  // Saves run one after another, so quick changes reach the server in order.
  let saving = Promise.resolve();
  function save(photos) {
    const changes = Object.fromEntries(photos.map(photo => [photo.path, photo.mark]));
    saving = saving
      .then(() => request('/api/mark', { changes }))
      .catch(async error => {
        showMessage(`Not saved. ${error.message}`);
        await load();
      });
  }

  // A stroke is one or more marks that are saved, and undone, together.
  let stroke = new Map(); // photo -> its mark before the stroke
  function setMark(photo, mark) {
    if (JSON.stringify(photo.mark) === JSON.stringify(mark)) return;
    if (!stroke.has(photo)) stroke.set(photo, photo.mark);
    photo.mark = mark;
    updateTile(photo);
  }
  const applyBrush = (photo, brush, adding) =>
    setMark(photo, adding ? brush.add(photo.mark) : brush.remove(photo.mark));

  function finishStroke() {
    if (!stroke.size) return;
    undoSteps.push(stroke);
    if (undoSteps.length > MAX_UNDO) undoSteps.shift();
    save([...stroke.keys()]);
    stroke = new Map();
    renderCounts();
  }

  function undo() {
    const step = undoSteps.pop();
    if (!step) {
      showMessage('There is nothing to undo.');
      return;
    }
    for (const [photo, mark] of step) {
      photo.mark = mark;
      updateTile(photo);
    }
    save([...step.keys()]);
    renderCounts();
    if ($('large').open) renderLarge();
    showMessage(`Undid the change to ${plural(step.size, 'photo')}.`);
  }

  // Loading

  // A run is a series of consecutive shot numbers with the same prefix, such as IMG_0012 and IMG_0013.
  function readPhotos(paths, marks) {
    let previous = null;
    let run = 0;
    return paths.map(path => {
      const parts = path.split('/');
      const shot = parts.at(-1).match(/^(.*?)(\d+)\.[^.]+$/);
      const photo = {
        path,
        folder: parts.length > 1 ? parts[0] : '',
        series: shot ? [...parts.slice(0, -1), shot[1]].join('/') : null,
        number: shot ? Number(shot[2]) : null,
        mark: marks[path] || null,
      };
      const continues = previous && shot && photo.series === previous.series && photo.number === previous.number + 1;
      if (!continues) run++;
      previous = photo;
      return { ...photo, run };
    });
  }

  const folderNames = () => [...new Set(library.photos.map(photo => photo.folder))];
  const folderTitle = name => name || library.root.split(/[/\\]/).at(-1);

  async function load() {
    const { photos, marks, ...state } = await request('/api/state');
    Object.assign(library, state, { photos: readPhotos(photos, marks) });
    undoSteps.length = 0;
    $('root').textContent = library.root || '';
    $('browse').hidden = !library.canBrowse;
    $('main').hidden = $('change-folder').hidden = $('open-export').hidden = !library.root;
    document.querySelector('#folder-dialog [data-close]').hidden = !library.root;
    if (!library.root) {
      $('folder-dialog').showModal();
      return;
    }
    if (view.folder !== KEPT && !folderNames().includes(view.folder)) view.folder = folderNames()[0];
    if (!brushFor(view.brush || '')) view.brush = '1';
    renderFilter();
    render();
    followPreviews();
  }

  let following = false;
  async function followPreviews() {
    if (following) return;
    following = true;
    for (;;) {
      const { done = 0, total = 0 } = await request('/api/progress').catch(() => ({}));
      if (done >= total) break;
      $('progress').textContent = `Making previews: ${done.toLocaleString()} of ${total.toLocaleString()}`;
      await new Promise(resolve => setTimeout(resolve, 1000));
    }
    $('progress').textContent = '';
    following = false;
  }

  // Folders, brushes and counts

  // The albums, and the photos that are in all of them, as [filter, name] pairs.
  function albumFilters() {
    const albums = library.albums.map(({ id, name }) => [`album-${id}`, name]);
    return albums.length > 1 ? [...albums, ['every', albums.length === 2 ? 'Both' : 'All albums']] : albums;
  }
  const showsAlbum = () => view.folder === KEPT && albumFilters().some(([value]) => value === view.filter);

  function albumButton([filter, name]) {
    const current = view.folder === KEPT && view.filter === filter;
    const count = library.photos.filter(filterFor(filter)).length;
    return button(
      { className: 'folder', aria: { current }, onclick: () => showFolder(KEPT, filter) },
      name,
      element('small', {}, plural(count, 'photo')),
    );
  }

  function folderButton(folder, title, detail, progress = null) {
    const meter = element('span', { className: 'meter' }, element('i', { style: { width: `${100 * progress}%` } }));
    return button(
      { className: 'folder', aria: { current: view.folder === folder && !showsAlbum() }, onclick: () => showFolder(folder) },
      title,
      element('small', {}, detail),
      progress === null ? null : meter,
    );
  }

  function renderFolders() {
    const kept = library.photos.filter(isKept).length;
    const folders = folderNames().map(name => {
      const photos = library.photos.filter(photo => photo.folder === name);
      const decided = photos.filter(photo => !isUndecided(photo)).length;
      const detail = `${decided} of ${photos.length} decided, ${photos.filter(isKept).length} kept`;
      return folderButton(name, folderTitle(name), detail, decided / photos.length);
    });
    $('folders').replaceChildren(
      folderButton(KEPT, 'All kept photos', plural(kept, 'photo')),
      ...albumFilters().map(albumButton),
      ...folders,
    );
  }

  function brushButton(brush, pressed, count, onclick) {
    return button(
      { className: `brush ${brush.className || ''}`, title: `Shortcut: ${brush.key}`, aria: { pressed }, onclick },
      brush.name,
      element('small', {}, count === null ? brush.key : count.toLocaleString()),
    );
  }

  function renderBrushes() {
    $('brushes').replaceChildren(
      ...brushes().map(brush => {
        const count = brush.className ? library.photos.filter(brush.isOn).length : null;
        return brushButton(brush, brush.key === view.brush, count, () => selectBrush(brush.key));
      }),
    );
  }

  function renderSummary() {
    const shown = plural(view.photos.length, 'photo');
    const undecided = view.photos.filter(isUndecided).length;
    $('summary').textContent = undecided ? `${shown}, ${undecided.toLocaleString()} undecided` : shown;
    $('undo').disabled = !undoSteps.length;
    $('skip-rest').disabled = view.folder === KEPT || !undecided;
  }

  function renderCounts() {
    renderFolders();
    renderBrushes();
    renderSummary();
  }

  function selectBrush(key) {
    view.brush = key;
    renderBrushes();
  }

  const FILTERS = { all: () => true, undecided: isUndecided, kept: isKept, skipped: isSkipped, every: isInEvery };
  const filterFor = value => FILTERS[value] || isIn(value.replace('album-', ''));

  function renderFilter() {
    const options = [
      ['all', 'All photos'],
      ['undecided', 'Undecided'],
      ['kept', 'Kept'],
      ['skipped', 'Skipped'],
      ...albumFilters(),
    ];
    if (!options.some(([value]) => value === view.filter)) view.filter = 'all';
    $('filter').replaceChildren(...options.map(([value, label]) => element('option', { value }, label)));
    $('filter').value = view.filter;
  }

  // Grid

  function labelsFor(photo) {
    if (isUndecided(photo)) return [];
    if (isSkipped(photo)) return [element('span', { className: 'skip' }, 'Skipped')];
    return library.albums.flatMap(({ id, name }, index) =>
      photo.mark.includes(id) ? [element('span', { className: `album-${index + 1}` }, name)] : [],
    );
  }

  function makeTile(photo, index) {
    const image = element('img', {
      loading: 'lazy',
      decoding: 'async',
      alt: '',
      src: `/preview/${photo.path.split('/').map(encodeURIComponent).join('/')}`,
    });
    return element(
      'div',
      { role: 'button', tabIndex: index ? -1 : 0 },
      image,
      element('div', { className: 'labels' }),
      button({ className: 'enlarge', tabIndex: -1, onclick: () => openLarge(index) }, 'View'),
    );
  }

  function updateTile(photo) {
    const tile = view.tileOf.get(photo);
    if (!tile) return;
    const labels = labelsFor(photo);
    const names = labels.map(label => label.textContent).join(', ') || 'Undecided';
    tile.className = `tile ${photo.run % 2 ? '' : 'other-run'} ${isSkipped(photo) ? 'skipped' : ''}`;
    tile.setAttribute('aria-label', `${photo.path}: ${names}`);
    tile.querySelector('.labels').replaceChildren(...labels);
  }

  // The photos on screen are chosen here only, so a photo stays in place while its mark changes.
  function renderGrid() {
    const inFolder = view.folder === KEPT ? isKept : photo => photo.folder === view.folder;
    const matches = filterFor(view.filter);
    view.photos = library.photos.filter(photo => inFolder(photo) && matches(photo));
    view.tiles = view.photos.map(makeTile);
    view.tileOf = new Map(view.photos.map((photo, index) => [photo, view.tiles[index]]));
    view.photos.forEach(updateTile);

    const nodes = view.tiles.flatMap((tile, index) => {
      const { folder } = view.photos[index];
      const startsFolder = view.folder === KEPT && (index === 0 || view.photos[index - 1].folder !== folder);
      return startsFolder ? [element('h2', { className: 'group' }, folderTitle(folder)), tile] : [tile];
    });
    const empty = element('p', { className: 'empty' }, 'No photos match. Choose another folder or change “Show”.');
    $('grid').replaceChildren(...(nodes.length ? nodes : [empty]));
    $('grid').scrollTop = 0;
  }

  function render() {
    renderGrid();
    renderCounts();
  }

  function showFolder(folder, filter = showsAlbum() ? 'all' : view.filter) {
    view.folder = folder;
    view.filter = $('filter').value = filter;
    if (folder === KEPT) request('/api/first', { folder: '' });
    else request('/api/first', { folder: folder ? `${folder}/` : '' });
    render();
  }

  const tileIndex = event => view.tiles.indexOf(event.target.closest('.tile'));
  let painting = null; // { brush, adding } while the mouse button is down
  let lastClicked = null;

  function startPainting(event) {
    const index = tileIndex(event);
    if (index < 0 || event.button !== 0 || event.target.closest('.enlarge')) return;
    event.preventDefault();
    focusTile(index);
    const brush = brushFor(view.brush);
    const photo = view.photos[index];
    const start = event.shiftKey ? view.photos.indexOf(lastClicked) : -1;
    if (start >= 0) {
      const range = view.photos.slice(Math.min(start, index), Math.max(start, index) + 1);
      for (const each of range) applyBrush(each, brush, true);
      finishStroke();
    } else {
      painting = { brush, adding: !brush.isOn(photo) };
      applyBrush(photo, brush, painting.adding);
    }
    lastClicked = photo;
  }

  function continuePainting(event) {
    const index = tileIndex(event);
    view.hovered = index < 0 ? null : index;
    if (!painting || index < 0) return;
    const photo = view.photos[index];
    if (painting.brush.isOn(photo) !== painting.adding) applyBrush(photo, painting.brush, painting.adding);
  }

  function focusTile(index) {
    for (const tile of view.tiles) if (tile.tabIndex === 0) tile.tabIndex = -1;
    view.tiles[index].tabIndex = 0;
    view.tiles[index].focus({ focusVisible: false });
  }

  function moveFocus(key) {
    const current = view.tiles.indexOf(document.activeElement);
    if (current < 0) return focusTile(0);
    const top = view.tiles[0].offsetTop;
    const columns = view.tiles.filter(tile => tile.offsetTop === top).length;
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns }[key];
    const next = current + step;
    if (view.tiles[next]) {
      focusTile(next);
      view.tiles[next].focus({ focusVisible: true });
      view.hovered = null;
    }
  }

  function skipRest() {
    const rest = view.photos.filter(isUndecided);
    for (const photo of rest) setMark(photo, []);
    finishStroke();
    showMessage(`Skipped ${plural(rest.length, 'photo')}. Press Z to undo.`);
  }

  // Large view

  const photoAddress = photo => `/photo/${photo.path.split('/').map(encodeURIComponent).join('/')}`;

  function openLarge(index) {
    if (!view.photos[index]) return;
    view.large = index;
    $('large').showModal();
    renderLarge();
  }

  function renderLarge() {
    const photo = view.photos[view.large];
    $('large-photo').classList.remove('zoomed');
    $('large-photo').src = photoAddress(photo);
    $('large-name').textContent = `${photo.path} (${view.large + 1} of ${view.photos.length})`;
    $('previous').disabled = view.large === 0;
    $('next').disabled = view.large === view.photos.length - 1;
    const labels = labelsFor(photo);
    const undecided = element('span', { className: 'undecided' }, 'Not marked yet');
    $('large-labels').replaceChildren(...(labels.length ? labels : [undecided]));
    $('large-brushes').replaceChildren(
      ...brushes().map(brush => brushButton(brush, brush.isOn(photo), null, () => markLarge(brush))),
    );
    for (const next of view.photos.slice(view.large + 1, view.large + 3)) new Image().src = photoAddress(next);
  }

  function markLarge(brush) {
    const photo = view.photos[view.large];
    const adding = !brush.isOn(photo);
    applyBrush(photo, brush, adding);
    finishStroke();
    if (adding && $('advance').checked && view.large < view.photos.length - 1) view.large++;
    renderLarge();
  }

  function moveLarge(step) {
    if (!view.photos[view.large + step]) return;
    view.large += step;
    renderLarge();
  }

  function aimZoom({ clientX, clientY }) {
    const stage = $('large-photo').parentNode.getBoundingClientRect();
    const x = (100 * (clientX - stage.left)) / stage.width;
    const y = (100 * (clientY - stage.top)) / stage.height;
    $('large-photo').style.transformOrigin = `${x}% ${y}%`;
  }

  // Dialogs

  function showError(form, error) {
    form.querySelector('.error').textContent = error ? error.message : '';
  }

  async function openFolder(event) {
    event.preventDefault();
    try {
      await request('/api/open', { path: $('folder-path').value.trim() });
      showError($('folder-form'), null);
      $('folder-dialog').close();
      view.folder = null;
      view.filter = 'all';
      await load();
    } catch (error) {
      showError($('folder-form'), error);
    }
  }

  async function browse() {
    const { path } = await request('/api/browse', {});
    if (path) $('folder-path').value = path;
  }

  function albumRow({ id = null, name = '' }) {
    const row = element(
      'li',
      {},
      element('input', { value: name, maxLength: 60, aria: { label: 'Album name' } }),
      button({ className: 'quiet', onclick: () => row.remove() || renderAlbumRows() }, 'Remove'),
    );
    row.albumId = id;
    return row;
  }

  // Colours and limits depend on how many rows there are.
  function renderAlbumRows() {
    const rows = [...$('album-rows').children];
    rows.forEach((row, index) => {
      row.querySelector('.swatch')?.remove();
      row.prepend(swatch(index));
      row.querySelector('button').disabled = rows.length === 1;
    });
    $('add-album').disabled = rows.length >= library.maxAlbums;
  }

  function editAlbums() {
    $('album-rows').replaceChildren(...library.albums.map(albumRow));
    renderAlbumRows();
    showError($('albums-form'), null);
    $('albums-dialog').showModal();
  }

  function addAlbum() {
    const row = albumRow({});
    $('album-rows').append(row);
    renderAlbumRows();
    row.querySelector('input').focus();
  }

  async function saveAlbums(event) {
    event.preventDefault();
    const rows = [...$('album-rows').children];
    const albums = rows.map(row => ({ id: row.albumId, name: row.querySelector('input').value }));
    const removed = library.albums.filter(({ id }) => !albums.some(album => album.id === id));
    const affected = library.photos.filter(photo => removed.some(({ id }) => isIn(id)(photo))).length;
    const warning = `Remove ${removed.map(({ name }) => name).join(' and ')}? This unmarks ${plural(affected, 'photo')} and cannot be undone.`;
    if (affected && !confirm(warning)) return;
    try {
      await saving;
      await request('/api/albums', { albums });
      $('albums-dialog').close();
      await load();
    } catch (error) {
      showError($('albums-form'), error);
    }
  }

  function openExport() {
    const undecided = library.photos.filter(isUndecided).length;
    $('export-path').textContent = library.export;
    $('export-table').replaceChildren(
      ...library.albums.map(({ id, name }, index) => {
        const count = library.photos.filter(isIn(id)).length;
        return element('tr', {}, element('td', {}, swatch(index), name), element('td', {}, plural(count, 'photo')));
      }),
    );
    $('export-note').textContent = [
      undecided ? `${plural(undecided, 'photo')} still undecided will not be copied.` : '',
      'Your originals are not changed. Exporting again replaces the earlier copies.',
    ].join(' ');
    $('export-result').textContent = '';
    $('show-export').hidden = true;
    $('export-dialog').showModal();
  }

  async function exportAlbums() {
    $('export').disabled = true;
    $('export-result').textContent = 'Copying photos…';
    try {
      await saving;
      const { counts } = await request('/api/export', {});
      const copied = Object.values(counts).reduce((total, count) => total + count, 0);
      $('export-result').textContent = `Done. Made ${copied.toLocaleString()} ${copied === 1 ? 'copy' : 'copies'}.`;
      $('show-export').hidden = false;
    } catch (error) {
      $('export-result').textContent = `The export stopped. ${error.message}`;
    }
    $('export').disabled = false;
  }

  // Events

  function onLargeKey(event) {
    const brush = brushFor(event.key);
    if (brush) markLarge(brush);
    else if (event.key === 'ArrowLeft') moveLarge(-1);
    else if (event.key === 'ArrowRight') moveLarge(1);
    else if (event.key === ' ') $('large').close();
    else return;
    event.preventDefault();
  }

  function onGridKey(event) {
    const focused = view.tiles.indexOf(document.activeElement);
    if (brushFor(event.key)) selectBrush(event.key.toUpperCase());
    else if (event.key.startsWith('Arrow') && view.tiles.length) moveFocus(event.key);
    else if (event.key === ' ' && (view.hovered !== null || focused >= 0)) openLarge(view.hovered ?? focused);
    else if (event.key === 'Enter' && focused >= 0) {
      const brush = brushFor(view.brush);
      applyBrush(view.photos[focused], brush, !brush.isOn(view.photos[focused]));
      finishStroke();
    } else return;
    event.preventDefault();
  }

  addEventListener('keydown', event => {
    const dialog = document.querySelector('dialog[open]');
    const typing = event.target.closest('input:not([type=checkbox]), select');
    if (!library.root || typing || event.altKey || (dialog && dialog !== $('large'))) return;
    if (event.key.toLowerCase() === 'z') {
      event.preventDefault();
      undo();
    } else if (!event.metaKey && !event.ctrlKey) {
      if (dialog) onLargeKey(event);
      else if (!event.target.closest('button')) onGridKey(event);
      else if (event.key !== ' ' && event.key !== 'Enter') onGridKey(event);
    }
  });

  $('grid').addEventListener('mousedown', startPainting);
  $('grid').addEventListener('mouseover', continuePainting);
  $('grid').addEventListener('mouseleave', () => (view.hovered = null));
  addEventListener('mouseup', () => {
    painting = null;
    finishStroke();
  });

  $('undo').onclick = undo;
  $('skip-rest').onclick = skipRest;
  $('edit-albums').onclick = editAlbums;
  $('add-album').onclick = addAlbum;
  $('albums-form').onsubmit = saveAlbums;
  $('change-folder').onclick = () => $('folder-dialog').showModal();
  $('folder-form').onsubmit = openFolder;
  $('browse').onclick = browse;
  $('open-help').onclick = () => $('help-dialog').showModal();
  $('open-export').onclick = openExport;
  $('export').onclick = exportAlbums;
  $('show-export').onclick = () => request('/api/show', {});
  $('previous').onclick = () => moveLarge(-1);
  $('next').onclick = () => moveLarge(1);
  $('large').onclose = () => focusTile(view.large);
  $('large-photo').onclick = event => {
    aimZoom(event);
    $('large-photo').classList.toggle('zoomed');
  };
  $('large-photo').onmousemove = event => {
    if ($('large-photo').classList.contains('zoomed')) aimZoom(event);
  };
  $('filter').onchange = () => {
    view.filter = $('filter').value;
    $('filter').blur();
    render();
  };
  for (const close of document.querySelectorAll('[data-close]')) {
    close.onclick = () => close.closest('dialog').close();
  }
  $('folder-dialog').oncancel = event => {
    if (!library.root) event.preventDefault();
  };

  function setTileSize(size) {
    document.documentElement.style.setProperty('--tile', `${size}px`);
    localStorage.setItem(TILE_SIZE, size);
  }
  $('size').value = localStorage.getItem(TILE_SIZE) || $('size').value;
  setTileSize($('size').value);
  $('size').oninput = () => setTileSize($('size').value);

  load().catch(() => showMessage('Keepers is not running. Start it again, then reload this page.'));
})();
