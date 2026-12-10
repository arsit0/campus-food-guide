const prefix = 'campus-food-guide:v1:'

function read(key, fallback = []) {
  try {
    const value = wx.getStorageSync(prefix + key)
    if (Array.isArray(fallback)) return Array.isArray(value) ? value : fallback
    return typeof value === typeof fallback && value !== '' ? value : fallback
  } catch (_) {
    return fallback
  }
}

function write(key, value, notify = true) {
  try {
    wx.setStorageSync(prefix + key, value)
    return true
  } catch (_) {
    if (notify) wx.showToast({ title: '本地保存失败', icon: 'none' })
    return false
  }
}

function remember(key, value, limit) {
  return write(key, [value, ...read(key).filter(item => item !== value)].slice(0, limit))
}

function clear(key) {
  try {
    wx.removeStorageSync(prefix + key)
    return true
  } catch (_) {
    wx.showToast({ title: '清除失败，请重试', icon: 'none' })
    return false
  }
}

module.exports = { read, write, remember, clear }
