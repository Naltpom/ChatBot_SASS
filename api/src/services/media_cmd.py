# Protocoles permis à chaque entrée : un fichier piégé ne peut pas ouvrir concat, subfile, data ni pipe ; http et https
# servent aux liens présignés du magasin des médias.
PROTOCOLS = "file,http,https,tcp,tls,crypto"


def media_cmd(*cmd: str) -> list[str]:
    """`cmd` avec `-protocol_whitelist` devant chaque entrée (`-i`) de ffmpeg, ou en tête des options de ffprobe."""
    out = [cmd[0]]
    if cmd[0] == "ffprobe":
        out += ["-protocol_whitelist", PROTOCOLS]
    for arg in cmd[1:]:
        if arg == "-i" and cmd[0] == "ffmpeg":
            out += ["-protocol_whitelist", PROTOCOLS]
        out.append(arg)
    return out
