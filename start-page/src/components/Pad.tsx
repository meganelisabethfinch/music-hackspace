import { PHOTO_SIZE } from "../lib/photos";

// Photo layers: the image, a dimming layer (lifts on hover, gone when armed) and a bottom scrim that keeps the label
// readable over any photo, light ones included.
export function PhotoBackdrop({ src, armed, eager }: { src: string; armed: boolean; eager: boolean }) {
  return (
    <>
      <img
        src={src}
        alt=""
        width={PHOTO_SIZE}
        height={PHOTO_SIZE}
        loading={eager ? "eager" : "lazy"}
        decoding="async"
        draggable={false}
        className="absolute inset-0 h-full w-full object-cover"
      />
      <span
        aria-hidden
        className={`pointer-events-none absolute inset-0 bg-bg transition-opacity duration-150 ${armed ? "opacity-0" : "opacity-25 group-hover:opacity-10"}`}
      />
      <span
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[linear-gradient(to_top,rgba(0,0,0,0.92)_0%,rgba(0,0,0,0.78)_40%,rgba(0,0,0,0)_85%)]"
      />
    </>
  );
}
