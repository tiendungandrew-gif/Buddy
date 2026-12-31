"use client";

import { Building2, Mail, Phone } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { PageHeading } from "@/components/ui/page-heading";
import { CONTACT_ROLES, useContacts } from "@/lib/employee";

export default function ContactsPage() {
  const { data, error } = useContacts();
  const contacts = data ?? [];

  return (
    <>
      <PageHeading
        title="Người liên hệ"
        description="Bạn không cần tìm đường một mình. Đây là những người sẵn sàng hỗ trợ."
      />
      {error && (
        <p role="alert" className="inline-notice warning">
          {error}
        </p>
      )}
      {!error && data && !contacts.length && (
        <p className="empty-state">
          Danh bạ chưa có ai. HR gán quản lý, người hướng dẫn và người phụ trách chủ đề thì danh
          sách này sẽ hiện ra.
        </p>
      )}
      <div className="contacts-grid">
        {contacts.map((contact) => (
          <article className="panel contact-card" key={contact.id}>
            <Avatar name={contact.full_name} />
            <h2>{contact.full_name}</h2>
            <span className="contact-role">{contact.title ?? CONTACT_ROLES[contact.kind]}</span>
            <p>{CONTACT_ROLES[contact.kind]}</p>
            {contact.department && (
              <div className="contact-location">
                <Building2 size={16} aria-hidden="true" />
                {contact.department}
              </div>
            )}
            <div className="contact-actions">
              {contact.phone ? (
                <a href={`tel:${contact.phone}`}>
                  <Phone size={16} aria-hidden="true" />
                  {contact.phone}
                </a>
              ) : (
                <span>
                  <Phone size={16} aria-hidden="true" />
                  Chưa có số nội bộ
                </span>
              )}
              {contact.email && (
                <a href={`mailto:${contact.email}`}>
                  <Mail size={16} aria-hidden="true" />
                  {contact.email}
                </a>
              )}
            </div>
          </article>
        ))}
      </div>
    </>
  );
}
