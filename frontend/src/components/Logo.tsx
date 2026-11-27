// Logo component using user-provided TINNI.AI logo
export function Logo({ size = 36 }: { size?: number }) {
  return (
    <img
      src="/logo.png"
      alt="TINNI.AI"
      className="brand-logo"
      style={{
        height: size,
        width: 'auto',
        maxWidth: '100%',
        objectFit: 'contain',
        borderRadius: 6,
        display: 'block',
      }}
    />
  )
}
