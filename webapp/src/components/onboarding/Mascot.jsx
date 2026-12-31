import React from "react";

export default function ZorvaMascot({ mood = "happy", size = 48, className = "" }) {
  const isCurious = mood === "curious";
  const isSpark = mood === "spark";
  const isCelebrate = mood === "celebrate";

  return (
    <span
      className={`zorva-mascot zorva-mascot--${mood}${className ? ` ${className}` : ""}`}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 64 64" width={size} height={size} fill="none">
        {/* Soft warm paper halo */}
        <circle cx="32" cy="34" r="26" fill="#F4EDE0" />

        {/* Page body with folded top-right corner */}
        <path
          d="M16 14C16 11.7909 17.7909 10 20 10H40L50 20V50C50 52.2091 48.2091 54 46 54H20C17.7909 54 16 52.2091 16 50V14Z"
          fill="#FFFFFF"
          stroke="#1C1B1A"
          strokeWidth="2.2"
          strokeLinejoin="round"
        />

        {/* Folded corner */}
        <path
          d="M40 10V17C40 18.6569 41.3431 20 43 20H50L40 10Z"
          fill="#F5E6CC"
          stroke="#1C1B1A"
          strokeWidth="2.2"
          strokeLinejoin="round"
        />

        {/* Small warm amber bookmark tab */}
        <path
          d="M22 10H29V18L25.5 15.8L22 18V10Z"
          fill="#C47B2B"
          stroke="#1C1B1A"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />

        {/* Face */}
        {isCelebrate ? (
          <>
            <path d="M24 32C24.8 30.2 27.2 30.2 28 32" stroke="#1C1B1A" strokeWidth="2.2" strokeLinecap="round" />
            <path d="M36 32C36.8 30.2 39.2 30.2 40 32" stroke="#1C1B1A" strokeWidth="2.2" strokeLinecap="round" />
            <path d="M27.5 37.5C29.4 40.2 34.6 40.2 36.5 37.5" stroke="#1C1B1A" strokeWidth="2.2" strokeLinecap="round" />
          </>
        ) : (
          <>
            <circle cx={isCurious ? 27 : 26} cy="32" r="2.2" fill="#1C1B1A" />
            <circle cx={isCurious ? 39 : 38} cy="32" r="2.2" fill="#1C1B1A" />
            {isCurious ? (
              <path d="M29.5 38.2C31.2 39 33.4 38.8 34.8 37.6" stroke="#1C1B1A" strokeWidth="2.1" strokeLinecap="round" />
            ) : (
              <path d="M28 37.5C29.8 39.6 34.2 39.6 36 37.5" stroke="#1C1B1A" strokeWidth="2.1" strokeLinecap="round" />
            )}
          </>
        )}

        {/* Warm cheek accents */}
        <circle cx="22.5" cy="35.5" r="2" fill="#E9B886" opacity="0.65" />
        <circle cx="41.5" cy="35.5" r="2" fill="#E9B886" opacity="0.65" />

        {/* Subtle ruled line on bottom of notepad */}
        <path d="M23 45.5H41" stroke="#DFDBD1" strokeWidth="2" strokeLinecap="round" />

        {/* Optional spark accent on enhance/celebrate */}
        {(isSpark || isCelebrate) && (
          <path
            className="zorva-mascot-spark"
            d="M52 7L53.4 10.6L57 12L53.4 13.4L52 17L50.6 13.4L47 12L50.6 10.6L52 7Z"
            fill={isCelebrate ? "#4D6B4A" : "#C47B2B"}
          />
        )}
      </svg>
    </span>
  );
}
