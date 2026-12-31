"use client";

import { useEffect, useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

export function Modal({
  title,
  children,
  onClose,
  className = "",
  open = true,
  modal = true,
}: {
  title: ReactNode;
  children: ReactNode;
  onClose: () => void;
  className?: string;
  open?: boolean;
  modal?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (open) {
      if (modal) {
        if (!dialog?.open) dialog?.showModal();
      } else {
        if (!dialog?.open) dialog?.show();
      }
    } else {
      if (dialog?.open) dialog?.close();
    }
    return () => {
      if (dialog?.open) dialog?.close();
    };
  }, [open, modal]);

  return (
    <dialog
      ref={dialogRef}
      className={`modal ${className}`}
      aria-labelledby={titleId}
      onCancel={onClose}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.preventDefault();
          onClose();
        }
      }}
    >
      <div className="modal-heading">
        <h2 id={titleId}>{title}</h2>
        <button
          type="button"
          className="icon-button"
          onClick={onClose}
          aria-label="Đóng cửa sổ"
        >
          <X size={20} />
        </button>
      </div>
      {children}
    </dialog>
  );
}
