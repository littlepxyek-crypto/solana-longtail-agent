# Naskah demo ≤3 menit (rekam layar HP/PC, suara sendiri)

0:00–0:20 — Masalah. "Setiap hari ada token Solana baru. Pertanyaannya selalu sama: aman atau rug? Jawaban di grup chat biasanya tebakan. Agent ini menjawab dengan data CoinGecko, dan setiap angka menunjukkan sumbernya."

0:20–1:10 — Check token dikenal. Jalankan `python3 agent.py check BONK`. Tunjuk: harga, reserve, GT Score, top-10 holder 40,4%, perubahan 24 jam, pembanding kategori Meme, cek silang authority ke Solana RPC. "Skor 80 dari 100, dan dua alasan pengurangannya tertulis. Tidak ada angka karangan: yang tidak dikembalikan API ditulis hilang dan kena penalti."

1:10–1:50 — Check token baru berisiko. Jalankan check pada mint baru dari `scan`. "Token berumur di bawah satu jam: skor 20, risiko tinggi, enam alasan. Agent yang sama, vonis berlawanan, karena datanya berlawanan."

1:50–2:30 — Watch + bahasa Indonesia. Jalankan `python3 agent.py watch BONK --lang id`. "Agent ini mengingat. Cek berikutnya melaporkan apa yang berubah sejak cek terakhir, dalam bahasa Indonesia untuk pengguna ritel di sini."

2:30–3:00 — Penutup. "Tanpa dependensi, jalan juga tanpa kunci API, read-only tanpa wallet. Data by CoinGecko API; skor adalah aturan agen sendiri. Repo di deskripsi."

Catatan rekam: tampilkan atribusi "Data by CoinGecko API" di kaki memo; jangan tampilkan kunci API di layar; unggah ke YouTube/Loom/X dengan tautan bisa dibuka siapa pun.
