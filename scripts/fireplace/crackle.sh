#!/bin/sh
# Mixes the Reading mode crackle: two real campfire recordings over a soft low rumble, as a 44-second loop. The file
# runs 46 s and its last 2 s repeat its first 2, so index.html can loop anywhere inside it (loopStart .5, length 44).
#
#   curl -o a.mp3 https://assets.mixkit.co/active_storage/sfx/1330/1330-preview.mp3     # Campfire crackles
#   curl -o b.mp3 https://assets.mixkit.co/active_storage/sfx/1329/1329-preview.mp3     # Campfire burning crackles
#   sh crackle.sh a.mp3 b.mp3 ../../media/crackle.mp3
#
# Mixkit Sound Effects Free License: fine inside a project like this one, not for passing on by themselves, so the
# recordings stay out of the repository.
set -e
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
ffmpeg -v error -y -stream_loop 3 -i "$1" -stream_loop 5 -i "$2" -f lavfi -i "anoisesrc=color=brown:r=44100:a=0.5:seed=7:d=50" -filter_complex "
 [0]aformat=channel_layouts=mono,highpass=f=90,volume=11dB,asoftclip=type=tanh[a];
 [1]aformat=channel_layouts=mono,highpass=f=90,volume=6dB,asoftclip=type=tanh,lowpass=f=7000[b];
 [2]aformat=channel_layouts=mono,highpass=f=45,lowpass=f=260,tremolo=f=0.35:d=0.35,volume=-13dB[c];
 [a][b][c]amix=inputs=3:normalize=0:duration=shortest,atrim=1:49,asetpts=N/SR/TB,volume=7dB,alimiter=limit=0.7:level=0[o]" \
 -map '[o]' -ar 44100 -c:a pcm_s16le "$T/mix.wav"
# 44 s loop whose first 2 s are a crossfade from what would have followed its end, then those 2 s again
ffmpeg -v error -y -i "$T/mix.wav" -filter_complex "
 [0]asplit=2[x][y];[x]atrim=44:46,asetpts=N/SR/TB[tail];[y]atrim=0:44,asetpts=N/SR/TB[body];
 [tail][body]acrossfade=d=1.99:c1=qsin:c2=qsin,atrim=0:44,asetpts=N/SR/TB,asplit=2[p][q];
 [q]atrim=0:2,asetpts=N/SR/TB[again];[p][again]concat=n=2:v=0:a=1[o]" -map '[o]' -c:a libmp3lame -b:a 128k "$3"
