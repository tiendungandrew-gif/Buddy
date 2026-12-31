import Image from "next/image";

export function Logo() {
  return (
    <span className="brand" translate="no">
      <Image className="brand-logo" src="/buddy-logo.png" alt="Buddy" width={64} height={64} />
    </span>
  );
}
