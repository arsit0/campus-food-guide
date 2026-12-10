const { paths } = require('./config')

function route(key, id) {
  return paths[key] + (id === undefined ? '' : '?id=' + encodeURIComponent(id))
}

function open(key, id) {
  wx.navigateTo({ url: route(key, id) })
}

function detail(id) { open('detail', id) }

function search(parameters = {}) {
  const query = Object.keys(parameters).map(key => key + '=' + encodeURIComponent(parameters[key])).join('&')
  wx.navigateTo({ url: paths.search + (query ? '?' + query : '') })
}

function selectTab(page, key) {
  const tab = page.getTabBar && page.getTabBar()
  if (tab) tab.setData({ selected: key })

}

function waterfall(items, bodyHeight = 229) {
  const columns = [[], []]
  const heights = [0, 0]
  items.forEach(item => {
    const index = heights[0] <= heights[1] ? 0 : 1
    columns[index].push(item)
    heights[index] += item.imageHeight + bodyHeight
  })
  return columns.map((items, id) => ({ id, items }))
}

function favoriteLookup(ids) {
  const lookup = {}
  ids.forEach(id => { lookup[id] = true })
  return lookup
}

function safeDecode(value = '') {
  try {
    return decodeURIComponent(value)
  } catch (_) {
    return value
  }
}

module.exports = { detail, open, route, search, selectTab, waterfall, favoriteLookup, safeDecode }
