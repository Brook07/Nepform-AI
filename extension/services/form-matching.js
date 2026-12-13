const ALIASES = {
  full_name: ["full name", "name", "पूरा नाम", "नाम"],
  full_name_ne: ["full name", "name", "पूरा नाम", "नाम"],
  full_name_en: ["full name", "name", "पूरा नाम", "नाम"],
  first_name: ["first name", "given name", "प्रथम नाम"],
  last_name: ["last name", "surname", "family name", "थर"],
  date_of_birth: ["date of birth", "birth date", "dob", "जन्म मिति"],
  date_of_birth_bs: ["date of birth bs", "birth date bs", "dob bs", "जन्म मिति वि सं"],
  date_of_birth_ad: ["date of birth ad", "birth date ad", "dob ad", "जन्म मिति ई सं"],
  citizenship_number: ["citizenship number", "citizenship no", "नागरिकता नम्बर"],
  national_id_number: ["national id number", "national identity number", "national identity card number", "राष्ट्रिय परिचयपत्र नम्बर"],
  gender: ["gender", "sex", "लिङ्ग"],
  father_name: ["father name", "father's name", "बुवाको नाम", "बाबुको नाम"],
  mother_name: ["mother name", "mother's name", "आमाको नाम"],
  permanent_address: ["permanent address", "स्थायी ठेगाना"],
  district: ["district", "जिल्ला"],
  municipality: ["municipality", "नगरपालिका", "गाउँपालिका"],
  ward_number: ["ward", "ward number", "ward no", "वडा नं"],
};

function normalize(text) {
  return String(text || "").normalize("NFKC").toLocaleLowerCase().replace(/[^\p{L}\p{M}\p{N}]+/gu, " ").trim();
}

function containsPhrase(descriptor, phrase) {
  const normalizedPhrase = normalize(phrase);
  return Boolean(normalizedPhrase) && ` ${descriptor} `.includes(` ${normalizedPhrase} `);
}

export function suggestMatches(fields, extractedFields) {
  return fields.map((formField) => {
    const descriptor = normalize([formField.label, formField.name, formField.id, formField.placeholder, formField.autocomplete].join(" "));
    const match = extractedFields.find((candidate) => {
      const key = normalize(candidate.key);
      const aliases = ALIASES[candidate.key] || [];
      return [key.replaceAll("_", " "), ...aliases].some((phrase) => containsPhrase(descriptor, phrase));
    });
    return { ...formField, suggestion: match || null };
  });
}
