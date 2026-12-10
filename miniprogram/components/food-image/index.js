Component({
  properties: {
    src: { type: String, observer() { this.setData({ failed: false }) } },
    alt: String,
    eager: Boolean
  },
  data: { failed: false },
  methods: {
    fallback() { this.setData({ failed: true }) }
  }
})
