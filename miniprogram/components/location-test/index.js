function validPoint({ latitude, longitude }) {
  return Number.isFinite(latitude) && Number.isFinite(longitude) && Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180
}

function distanceMeters(point, target) {
  const radians = value => value * Math.PI / 180
  const deltaLat = radians(target.latitude - point.latitude)
  const deltaLon = radians(target.longitude - point.longitude)
  const haversine = Math.sin(deltaLat / 2) ** 2 +
    Math.cos(radians(point.latitude)) * Math.cos(radians(target.latitude)) * Math.sin(deltaLon / 2) ** 2
  return 2 * 6371008.8 * Math.asin(Math.sqrt(Math.min(1, haversine)))
}

function coordinateText(number) {
  const [decimal, exponent] = String(number).split('e-')
  if (exponent) {
    const sign = number < 0 ? '-' : ''
    const digits = decimal.replace(/[-.]/g, '')
    return sign + '0.' + '0'.repeat(Number(exponent) - 1) + digits
  }
  const [whole, fractional = ''] = decimal.split('.')
  return whole + '.' + fractional.padEnd(6, '0')
}

function metric(value) {
  return Number.isFinite(value) && value >= 0 ? String(value) + ' 米' : '未返回'
}

Component({
  properties: { target: Object },
  data: { open: false, busy: false, error: '', needsPrivacy: false, needsSettings: false, samples: [] },
  lifetimes: {
    attached() { this.active = true },
    detached() { this.active = false }
  },
  methods: {
    toggle() { this.setData({ open: !this.data.open }) },
    measure() {
      if (this.data.busy) return
      this.setData({ busy: true, error: '', needsPrivacy: false, needsSettings: false })
      if (!wx.getPrivacySetting) { this.locate(); return }
      wx.getPrivacySetting({
        success: ({ needAuthorization }) => {
          if (!this.active) return
          if (needAuthorization) this.setData({ busy: false, needsPrivacy: true })
          else this.locate()
        },
        fail: () => this.feedback('无法确认隐私授权状态，请稍后重试。')
      })
    },
    agree() { this.measure() },
    privacyContract() {
      wx.openPrivacyContract({ fail: () => this.feedback('无法打开隐私保护指引，请检查小程序后台配置。') })
    },
    settings() {
      wx.openSetting({
        success: ({ authSetting }) => {
          if (!this.active) return
          if (authSetting['scope.userLocation']) this.setData({ needsSettings: false, error: '已允许位置权限，请重新定位。' })
        },
        fail: () => this.feedback('无法打开权限设置，请在微信小程序设置中检查位置权限。', { needsSettings: true })
      })
    },
    locate() {
      wx.getLocation({
        type: 'gcj02', isHighAccuracy: true, highAccuracyExpireTime: 5000,
        success: result => {
          if (!this.active) return
          const target = this.data.target
          if (!validPoint(result) || !validPoint(target)) {
            this.feedback('坐标无效，未保存此次结果。')
            return
          }
          const sequence = (this.sequence || 0) + 1
          this.sequence = sequence
          const sample = {
            sequence, time: new Date().toTimeString().slice(0, 8),
            latitude: coordinateText(result.latitude), longitude: coordinateText(result.longitude),
            accuracy: metric(result.accuracy), horizontalAccuracy: metric(result.horizontalAccuracy),
            distance: String(Math.round(distanceMeters(result, target))) + ' 米'
          }
          this.setData({ busy: false, samples: [sample, ...this.data.samples].slice(0, 5) })
        },
        fail: error => {
          const message = error.errMsg || ''
          if (/privacy|隐私/i.test(message)) {
            this.feedback('微信隐私授权未完成。请检查隐私指引、定位接口声明及微信公众平台权限。')
          } else if (/auth deny|auth denied|authorize.*deny|permission denied|拒绝/i.test(message)) {
            this.feedback('未获得位置权限。可打开授权设置后重试。', { needsSettings: true })
          } else if (/frequency|too frequent|频繁/i.test(message)) {
            this.feedback('定位请求过于频繁，请稍等片刻后重试。')
          } else {
            this.feedback('定位失败。请检查微信及系统定位权限、接口开通情况和定位环境后重试。')
          }
        }
      })
    },
    feedback(error, extra = {}) {
      if (this.active) this.setData({ busy: false, error, ...extra })
    }
  }
})
