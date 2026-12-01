// Exact quantity × average-price preview at cent precision; no binary float arithmetic.
export function investedPreview(quantity:string,average:string):string|null {
  function units(input:string):bigint|null {
    if(!/^\d{1,20}(\.\d{0,8})?$/.test(input))return null;
    const [whole,fraction='']=input.split('.');
    return BigInt(whole)*100000000n+BigInt(fraction.padEnd(8,'0'));
  }
  const q=units(quantity),p=units(average);
  if(q===null||p===null)return null;
  const cents=(q*p+50000000000000n)/100000000000000n;
  return `R$ ${(cents/100n).toLocaleString('pt-BR')},${(cents%100n).toString().padStart(2,'0')}`;
}
