const { isNavigationTestStore } = require('../utils/navigation-test-data')

function verifiedLocation(store) {
  if (!store || store.isDemo || store.locationVerified !== true || store.coordinateSystem !== 'GCJ-02') return false
  const { latitude, longitude } = store
  return Number.isFinite(latitude) && Number.isFinite(longitude) &&
    Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180 && (latitude !== 0 || longitude !== 0)
}

function offerAddress(store, reason) {
  const address = store && store.address
  wx.showModal({
    title: '到店导航', content: reason, showCancel: Boolean(address),
    confirmText: address ? '复制地址' : '知道了',
    success({ confirm }) {
      if (!confirm || !address) return
      wx.setClipboardData({
        data: address,
        success() { wx.showToast({ title: '地址已复制', icon: 'none' }) },
        fail() { wx.showToast({ title: '复制失败，请重试', icon: 'none' }) }
      })
    }
  })
}

function navigateToStore(store) {
  const testing = isNavigationTestStore(store)
  if (!testing && !verifiedLocation(store)) {
    offerAddress(store, store && store.isDemo ? '这是演示门店，暂无真实坐标。可复制演示地址。' :
      '门店位置尚未核实，暂时无法打开地图。')
    return
  }
  wx.openLocation({
    latitude: store.latitude,
    longitude: store.longitude,
    name: store.name,
    ...(store.address ? { address: store.address } : {}),
    scale: testing ? 18 : 16,
    success(result) {
      if (testing) console.log('地图打开成功', result)
    },
    fail(error) {
      if (testing) console.error('地图打开失败', error)
      if (/cancel/i.test(error.errMsg || '')) return
      offerAddress(store, testing ? '微信地图未能打开测试点。请在手机微信中重试并查看控制台错误。' :
        '微信地图打开失败，可复制门店地址。')
    }
  })
}

module.exports = { navigateToStore }
