import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPixelatedPass } from 'three/addons/postprocessing/RenderPixelatedPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import characterUrl from '../assets/nightdude-rigged.glb?url';
import './style.css';

const canvas = document.querySelector('#world');
const loadingScreen = document.querySelector('#loading');
const loadingProgress = document.querySelector('#loading-progress');
const loadingCopy = document.querySelector('#loading-copy');
const introScreen = document.querySelector('#intro');
const enterButton = document.querySelector('#enter-world');
const hud = document.querySelector('#hud');
const statusCopy = document.querySelector('#status-copy');
const locationName = document.querySelector('#location-name');
const fpsReadout = document.querySelector('#fps-readout');
const toast = document.querySelector('#toast');
const errorPanel = document.querySelector('#error-panel');

const WORLD = {
  halfWidth: 17,
  halfDepth: 13,
  walkSpeed: 2.45,
  runSpeed: 4.65,
  playerScale: 1.65,
};

const input = {
  forward: false,
  back: false,
  left: false,
  right: false,
  run: false,
};

const clockState = {
  lastFrame: 0,
  fpsFrames: 0,
  fpsElapsed: 0,
  elapsed: 0,
};

let renderer;
let composer;
let camera;
let scene;
let controls;
let playerRoot;
let playerVisual;
let mixer;
let currentAction;
let actions = {};
let playerReady = false;
let started = false;
let targetYaw = Math.PI;
let moth;
let mothLeftWing;
let mothRightWing;
let mothCurve;
let candles = [];
let particles;
let particlePositions;
let collisionBodies = [];
let activeToastTimer = 0;
let moving = false;
let running = false;

const v3 = (x, y, z) => new THREE.Vector3(x, y, z);
const clamp = THREE.MathUtils.clamp;
const lerp = THREE.MathUtils.lerp;

function showError(message) {
  errorPanel.textContent = message;
  errorPanel.classList.remove('is-hidden');
}

function makeCanvasTexture(draw, width = 512, height = 512) {
  const canvasTextureSource = document.createElement('canvas');
  canvasTextureSource.width = width;
  canvasTextureSource.height = height;
  const ctx = canvasTextureSource.getContext('2d');
  draw(ctx, width, height);
  const texture = new THREE.CanvasTexture(canvasTextureSource);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.wrapS = THREE.RepeatWrapping;
  texture.wrapT = THREE.RepeatWrapping;
  texture.magFilter = THREE.NearestFilter;
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.generateMipmaps = true;
  texture.anisotropy = 4;
  return texture;
}

function createStoneTexture() {
  return makeCanvasTexture((ctx, width, height) => {
    ctx.fillStyle = '#59606a';
    ctx.fillRect(0, 0, width, height);
    const tile = 128;
    for (let y = 0; y < height; y += tile) {
      for (let x = 0; x < width; x += tile) {
        const shift = (Math.floor(y / tile) % 2) * 13;
        const shade = 74 + Math.floor(Math.random() * 18);
        ctx.fillStyle = 'rgb(' + shade + ',' + (shade + 4) + ',' + (shade + 10) + ')';
        ctx.fillRect(x + shift + 2, y + 2, tile - 5, tile - 5);
        ctx.fillStyle = 'rgba(11,17,25,0.42)';
        ctx.fillRect(x + shift, y, tile, 3);
        ctx.fillRect(x + shift, y, 3, tile);
        ctx.fillStyle = 'rgba(218,215,201,0.055)';
        ctx.fillRect(x + shift + 8, y + 8, tile - 17, 1);
        for (let n = 0; n < 34; n += 1) {
          const px = x + shift + 8 + Math.random() * (tile - 20);
          const py = y + 8 + Math.random() * (tile - 20);
          const alpha = 0.025 + Math.random() * 0.06;
          ctx.fillStyle = 'rgba(9,14,20,' + alpha + ')';
          ctx.fillRect(px, py, 1 + Math.random() * 3, 1 + Math.random() * 2);
        }
      }
    }
    const vignette = ctx.createRadialGradient(width * 0.5, height * 0.5, 40, width * 0.5, height * 0.5, width * 0.7);
    vignette.addColorStop(0, 'rgba(255,255,255,0)');
    vignette.addColorStop(1, 'rgba(4,8,13,0.28)');
    ctx.fillStyle = vignette;
    ctx.fillRect(0, 0, width, height);
  });
}

function createWallTexture() {
  return makeCanvasTexture((ctx, width, height) => {
    ctx.fillStyle = '#555c65';
    ctx.fillRect(0, 0, width, height);
    const brickW = 96;
    const brickH = 48;
    for (let y = 0; y < height; y += brickH) {
      for (let x = 0; x < width; x += brickW) {
        const offset = (Math.floor(y / brickH) % 2) * 48;
        const light = 68 + Math.floor(Math.random() * 17);
        ctx.fillStyle = 'rgb(' + light + ',' + (light + 3) + ',' + (light + 9) + ')';
        ctx.fillRect(x + offset + 2, y + 2, brickW - 4, brickH - 4);
        ctx.fillStyle = 'rgba(8,13,20,0.35)';
        ctx.fillRect(x + offset, y, brickW, 2);
        ctx.fillRect(x + offset, y, 2, brickH);
        ctx.fillStyle = 'rgba(225,213,192,0.08)';
        ctx.fillRect(x + offset + 7, y + 7, brickW - 18, 1);
      }
    }
  });
}

function createStainedGlassTexture() {
  return makeCanvasTexture((ctx, width, height) => {
    ctx.fillStyle = '#111c2a';
    ctx.fillRect(0, 0, width, height);
    const colors = ['#2b5366', '#557b83', '#9c7958', '#53638a', '#b48c5d', '#2b4157'];
    const columns = 5;
    const cellW = width / columns;
    const cellH = height / 5;
    for (let row = 0; row < 5; row += 1) {
      for (let col = 0; col < columns; col += 1) {
        const x = col * cellW;
        const y = row * cellH;
        ctx.fillStyle = colors[(row * 2 + col) % colors.length];
        ctx.fillRect(x + 5, y + 5, cellW - 10, cellH - 10);
        ctx.fillStyle = 'rgba(242,201,131,0.34)';
        ctx.fillRect(x + cellW * 0.5 - 2, y + 6, 4, cellH - 12);
        ctx.fillRect(x + 6, y + cellH * 0.5 - 2, cellW - 12, 4);
        ctx.strokeStyle = 'rgba(20,25,36,0.95)';
        ctx.lineWidth = 5;
        ctx.strokeRect(x + 3, y + 3, cellW - 6, cellH - 6);
      }
    }
    ctx.strokeStyle = '#c99f67';
    ctx.lineWidth = 8;
    ctx.strokeRect(4, 4, width - 8, height - 8);
    ctx.strokeStyle = 'rgba(238,207,156,0.45)';
    ctx.lineWidth = 2;
    ctx.strokeRect(14, 14, width - 28, height - 28);
  }, 128, 256);
}

function box(parent, width, height, depth, material, position, options = {}) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), material);
  mesh.position.set(position[0], position[1], position[2]);
  mesh.castShadow = options.castShadow !== false;
  mesh.receiveShadow = options.receiveShadow !== false;
  parent.add(mesh);
  return mesh;
}

function cylinder(parent, radiusTop, radiusBottom, height, material, position, segments = 12) {
  const mesh = new THREE.Mesh(
    new THREE.CylinderGeometry(radiusTop, radiusBottom, height, segments),
    material
  );
  mesh.position.set(position[0], position[1], position[2]);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  parent.add(mesh);
  return mesh;
}

function addArch(parent, x, z, radius = 2.15, springY = 5.25, rotationY = 0) {
  const arch = new THREE.Mesh(
    new THREE.TorusGeometry(radius, 0.23, 8, 24, Math.PI),
    new THREE.MeshStandardMaterial({ color: 0x7d7a75, roughness: 0.9, flatShading: true })
  );
  arch.position.set(x, springY, z);
  arch.rotation.set(0, rotationY, 0);
  arch.castShadow = true;
  arch.receiveShadow = true;
  parent.add(arch);
  return arch;
}

function createPillar(parent, x, z, material, scale = 1) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  group.scale.setScalar(scale);
  parent.add(group);
  cylinder(group, 1.0, 1.08, 0.36, material, [0, 0.18, 0], 8);
  cylinder(group, 0.58, 0.72, 0.24, material, [0, 0.48, 0], 8);
  cylinder(group, 0.47, 0.53, 4.25, material, [0, 2.72, 0], 8);
  cylinder(group, 0.68, 0.48, 0.2, material, [0, 4.92, 0], 8);
  cylinder(group, 0.9, 0.72, 0.28, material, [0, 5.13, 0], 8);
  const capital = new THREE.Mesh(
    new THREE.BoxGeometry(1.45, 0.22, 1.45),
    material
  );
  capital.position.y = 5.38;
  capital.castShadow = true;
  group.add(capital);
  collisionBodies.push({ x, z, radius: 0.8 });
  return group;
}

function createCandle(parent, x, z, height, threshold = 0) {
  const group = new THREE.Group();
  group.position.set(x, 0, z);
  parent.add(group);

  const brass = new THREE.MeshStandardMaterial({ color: 0x9b7549, metalness: 0.55, roughness: 0.42 });
  const wax = new THREE.MeshStandardMaterial({ color: 0xd1c2a7, roughness: 0.94 });
  const flameMaterial = new THREE.MeshStandardMaterial({
    color: 0xffd08d,
    emissive: 0xff9f4d,
    emissiveIntensity: 0.15,
    roughness: 0.38,
  });

  cylinder(group, height * 0.19, height * 0.22, 0.1, brass, [0, 0.05, 0], 8);
  cylinder(group, height * 0.12, height * 0.16, height, wax, [0, height * 0.56, 0], 8);
  cylinder(group, 0.08, 0.09, 0.12, brass, [0, height + 0.04, 0], 8);

  const flame = new THREE.Mesh(new THREE.SphereGeometry(0.095, 8, 8), flameMaterial);
  flame.position.set(0, height + 0.19, 0);
  flame.scale.set(0.78, 1.45, 0.78);
  group.add(flame);

  const light = new THREE.PointLight(0xffb875, 0.08, 4.8, 2);
  light.position.set(0, height + 0.25, 0);
  group.add(light);

  const candle = {
    group,
    flame,
    flameMaterial,
    light,
    threshold,
    lit: false,
    baseIntensity: 2.15,
    phase: Math.random() * Math.PI * 2,
  };
  candles.push(candle);
  return candle;
}

function addWallWindow(parent, x, z, rotationY, glassTexture) {
  const frameMaterial = new THREE.MeshStandardMaterial({ color: 0x6d6459, roughness: 0.82, flatShading: true });
  const glassMaterial = new THREE.MeshBasicMaterial({ map: glassTexture, side: THREE.DoubleSide, toneMapped: true });
  const frame = new THREE.Group();
  frame.position.set(x, 4.1, z);
  frame.rotation.y = rotationY;
  parent.add(frame);

  box(frame, 3.8, 5.5, 0.24, frameMaterial, [0, 0, 0]);
  const glass = new THREE.Mesh(new THREE.PlaneGeometry(3.35, 4.9), glassMaterial);
  glass.position.z = 0.15;
  frame.add(glass);

  const arch = new THREE.Mesh(
    new THREE.TorusGeometry(1.75, 0.12, 6, 24, Math.PI),
    frameMaterial
  );
  arch.position.y = 2.7;
  arch.position.z = 0.18;
  frame.add(arch);

  const glow = new THREE.PointLight(0x739bb0, 0.6, 8, 2);
  glow.position.set(0, 0.2, 0.8);
  frame.add(glow);
}

function createMoth(parent) {
  const group = new THREE.Group();
  const bodyMaterial = new THREE.MeshStandardMaterial({
    color: 0xe9d8b8,
    emissive: 0x8c704a,
    emissiveIntensity: 0.55,
    roughness: 0.8,
  });
  const wingMaterial = new THREE.MeshStandardMaterial({
    color: 0xd9c8a9,
    emissive: 0x9a794f,
    emissiveIntensity: 0.65,
    roughness: 0.82,
    side: THREE.DoubleSide,
    flatShading: true,
  });

  const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.045, 0.12, 2, 5), bodyMaterial);
  body.rotation.z = Math.PI * 0.5;
  group.add(body);

  const makeWing = (side) => {
    const pivot = new THREE.Group();
    pivot.position.set(0, 0.02, side * 0.025);
    const shape = new THREE.Shape();
    shape.moveTo(0, 0);
    shape.quadraticCurveTo(0.12, 0.13, 0.28, 0.04);
    shape.quadraticCurveTo(0.2, -0.07, 0, 0);
    const wing = new THREE.Mesh(new THREE.ShapeGeometry(shape, 4), wingMaterial);
    wing.rotation.y = side > 0 ? 0.22 : Math.PI - 0.22;
    wing.scale.set(0.72, 0.72, 0.72);
    pivot.add(wing);
    group.add(pivot);
    return pivot;
  };

  const left = makeWing(-1);
  const right = makeWing(1);
  group.scale.setScalar(1.0);
  parent.add(group);

  const glow = new THREE.PointLight(0xffcf91, 1.15, 3.5, 2);
  group.add(glow);

  moth = group;
  mothLeftWing = left;
  mothRightWing = right;
  return group;
}

function createDust(parent) {
  const count = 280;
  const positions = new Float32Array(count * 3);
  const velocities = new Float32Array(count);
  for (let i = 0; i < count; i += 1) {
    positions[i * 3] = (Math.random() - 0.5) * 32;
    positions[i * 3 + 1] = 0.25 + Math.random() * 7.5;
    positions[i * 3 + 2] = (Math.random() - 0.5) * 24;
    velocities[i] = 0.12 + Math.random() * 0.28;
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  const material = new THREE.PointsMaterial({
    color: 0xd2b88d,
    size: 0.035,
    transparent: true,
    opacity: 0.42,
    depthWrite: false,
    sizeAttenuation: true,
  });
  const points = new THREE.Points(geometry, material);
  parent.add(points);
  particles = points;
  particlePositions = velocities;
}

function buildSanctum() {
  const stoneTexture = createStoneTexture();
  const wallTexture = createWallTexture();
  const glassTexture = createStainedGlassTexture();

  const stone = new THREE.MeshStandardMaterial({
    map: stoneTexture,
    color: 0xb9b5b0,
    roughness: 0.94,
    metalness: 0.02,
    flatShading: true,
  });
  const darkStone = new THREE.MeshStandardMaterial({
    map: wallTexture,
    color: 0x8e9298,
    roughness: 0.95,
    flatShading: true,
  });
  const trim = new THREE.MeshStandardMaterial({
    color: 0x6f655e,
    roughness: 0.86,
    flatShading: true,
  });
  const brass = new THREE.MeshStandardMaterial({
    color: 0x98764f,
    metalness: 0.48,
    roughness: 0.48,
  });
  const darkWood = new THREE.MeshStandardMaterial({
    color: 0x352a27,
    roughness: 0.84,
    flatShading: true,
  });
  const shadowMaterial = new THREE.MeshStandardMaterial({
    color: 0x202a34,
    roughness: 1,
    flatShading: true,
  });

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(36, 28), stone);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -0.12;
  floor.receiveShadow = true;
  scene.add(floor);

  const subfloor = box(scene, 37, 0.65, 29, shadowMaterial, [0, -0.48, 0], { castShadow: false });
  subfloor.receiveShadow = true;

  // Perimeter walls, with the southern entrance kept open for a clear start view.
  box(scene, 36, 8.5, 0.9, darkStone, [0, 4.15, -14.1]);
  box(scene, 0.9, 8.5, 28, darkStone, [-18.1, 4.15, 0], { castShadow: false });
  box(scene, 0.9, 8.5, 28, darkStone, [18.1, 4.15, 0], { castShadow: false });
  box(scene, 13, 8.5, 0.9, darkStone, [-11.5, 4.15, 14.1]);
  box(scene, 13, 8.5, 0.9, darkStone, [11.5, 4.15, 14.1]);

  // North and side transepts.
  for (const x of [-12, -4, 4, 12]) {
    const pil = createPillar(scene, x, -11.8, trim, 1.05);
    addArch(scene, x + 3.6, -11.45, 3.6, 5.3, 0);
    pil.rotation.y = (x % 8) * 0.01;
  }
  for (const z of [-8, 0, 8]) {
    createPillar(scene, -16.7, z, trim, 0.96);
    createPillar(scene, 16.7, z, trim, 0.96);
  }

  // Side arches and windows.
  for (const z of [-7, 1, 9]) {
    const leftArch = new THREE.Mesh(
      new THREE.TorusGeometry(2.0, 0.2, 8, 24, Math.PI),
      trim
    );
    leftArch.position.set(-16.25, 5.0, z);
    leftArch.rotation.y = Math.PI / 2;
    leftArch.rotation.z = Math.PI / 2;
    scene.add(leftArch);

    const rightArch = leftArch.clone();
    rightArch.position.x = 16.25;
    rightArch.rotation.y = -Math.PI / 2;
    scene.add(rightArch);
  }

  addWallWindow(scene, -8, -13.6, 0, glassTexture);
  addWallWindow(scene, 0, -13.6, 0, glassTexture);
  addWallWindow(scene, 8, -13.6, 0, glassTexture);

  // The central nave: broad stone path, a worn rug and a ring of old runes.
  const rugMaterial = new THREE.MeshStandardMaterial({
    color: 0x314152,
    roughness: 0.97,
    flatShading: true,
  });
  const rug = new THREE.Mesh(new THREE.PlaneGeometry(7.5, 17), rugMaterial);
  rug.rotation.x = -Math.PI / 2;
  rug.position.set(0, 0.015, 3.1);
  scene.add(rug);

  for (let z = -4; z <= 11; z += 3) {
    const borderA = box(scene, 0.12, 0.025, 2.8, brass, [-3.65, 0.03, z], { castShadow: false });
    const borderB = borderA.clone();
    borderB.position.x = 3.65;
    scene.add(borderB);
  }

  const runeOuter = new THREE.Mesh(
    new THREE.TorusGeometry(4.05, 0.045, 6, 64),
    new THREE.MeshStandardMaterial({
      color: 0x8d755a,
      emissive: 0x342315,
      emissiveIntensity: 0.5,
      roughness: 0.75,
    })
  );
  runeOuter.rotation.x = Math.PI / 2;
  runeOuter.position.set(0, 0.045, -3.2);
  scene.add(runeOuter);

  const runeInner = new THREE.Mesh(
    new THREE.TorusGeometry(3.2, 0.025, 6, 64),
    new THREE.MeshStandardMaterial({ color: 0x6d8491, emissive: 0x1f3a48, emissiveIntensity: 0.4 })
  );
  runeInner.rotation.x = Math.PI / 2;
  runeInner.position.set(0, 0.05, -3.2);
  scene.add(runeInner);

  // Raised dais and altar.
  const dais = new THREE.Group();
  dais.position.set(0, 0, -8.7);
  scene.add(dais);
  box(dais, 11.5, 0.38, 4.8, trim, [0, 0.18, 0]);
  box(dais, 9.8, 0.25, 4.0, stone, [0, 0.47, 0]);
  box(dais, 4.2, 0.42, 1.35, brass, [0, 0.77, -0.4]);
  box(dais, 3.7, 0.2, 1.1, stone, [0, 1.08, -0.4]);

  const altarGlow = new THREE.PointLight(0x91b3c0, 1.35, 10, 2);
  altarGlow.position.set(0, 2.5, -9.1);
  scene.add(altarGlow);

  // A pair of carved tombs along the side aisles.
  for (const side of [-1, 1]) {
    for (const z of [-4.5, 3.5]) {
      const tomb = new THREE.Group();
      tomb.position.set(side * 10.3, 0, z);
      scene.add(tomb);
      box(tomb, 3.15, 0.55, 1.55, darkStone, [0, 0.28, 0]);
      box(tomb, 2.8, 0.24, 1.35, trim, [0, 0.67, 0]);
      const lid = box(tomb, 2.45, 0.22, 1.1, stone, [0, 0.88, 0]);
      lid.rotation.z = -0.025;
      box(tomb, 0.52, 0.09, 0.11, brass, [0, 1.02, -0.04], { castShadow: false });
      collisionBodies.push({ x: side * 10.3, z, radius: 2.0 });
    }
  }

  // Low bookshelves, benches and broken plinths give the room lived-in scale.
  for (const side of [-1, 1]) {
    const shelf = new THREE.Group();
    shelf.position.set(side * 14.6, 0, 1.5);
    scene.add(shelf);
    box(shelf, 0.52, 2.65, 4.8, darkWood, [0, 1.33, 0]);
    for (let level = 0; level < 4; level += 1) {
      box(shelf, 0.72, 0.1, 5.0, brass, [0, 0.42 + level * 0.63, 0], { castShadow: false });
    }
    for (let i = 0; i < 17; i += 1) {
      const book = box(
        shelf,
        0.34,
        0.34 + Math.random() * 0.25,
        0.18,
        new THREE.MeshStandardMaterial({
          color: [0x6f4940, 0x354c5c, 0x8a6c45, 0x4c494f][i % 4],
          roughness: 0.9,
          flatShading: true,
        }),
        [0.37, 0.67 + (i % 4) * 0.63, -1.95 + (i % 9) * 0.47]
      );
      book.rotation.y = Math.random() * 0.12;
      book.castShadow = true;
    }
  }

  // Braziers and their small pools of warm light.
  for (const x of [-7.3, 7.3]) {
    const brazier = new THREE.Group();
    brazier.position.set(x, 0, -5.3);
    scene.add(brazier);
    collisionBodies.push({ x, z: -5.3, radius: 0.78 });
    cylinder(brazier, 0.54, 0.65, 0.18, brass, [0, 0.1, 0], 8);
    cylinder(brazier, 0.22, 0.32, 1.0, trim, [0, 0.68, 0], 8);
    cylinder(brazier, 0.58, 0.22, 0.2, brass, [0, 1.28, 0], 8);
    const fire = new THREE.Mesh(
      new THREE.SphereGeometry(0.24, 8, 8),
      new THREE.MeshStandardMaterial({ color: 0xffc477, emissive: 0xff7c2d, emissiveIntensity: 2.5 })
    );
    fire.position.y = 1.63;
    fire.scale.y = 1.55;
    brazier.add(fire);
    const fireLight = new THREE.PointLight(0xffa45e, 2.0, 7, 2);
    fireLight.position.y = 1.75;
    brazier.add(fireLight);
  }

  // Candle stations form the visual ritual the moth moves through.
  const candlePositions = [
    [-5.2, -9.0, 1.25, 0.08],
    [-2.7, -9.8, 1.45, 0.27],
    [0.0, -10.0, 1.65, 0.46],
    [2.7, -9.8, 1.45, 0.65],
    [5.2, -9.0, 1.25, 0.84],
  ];
  candlePositions.forEach((entry) => {
    const candle = createCandle(dais, entry[0], entry[1] + 8.7, entry[2], entry[3]);
    candle.group.position.z = entry[1] + 8.7;
  });

  // More candles are already burning in the side aisles.
  for (const side of [-1, 1]) {
    for (const z of [-10.2, -1.7, 6.7]) {
      const sconce = new THREE.Group();
      sconce.position.set(side * 15.1, 2.15, z);
      scene.add(sconce);
      box(sconce, 0.68, 0.12, 0.68, brass, [0, 0, 0]);
      cylinder(sconce, 0.11, 0.14, 0.65, brass, [0, 0.39, 0], 8);
      const flame = new THREE.Mesh(
        new THREE.SphereGeometry(0.085, 8, 8),
        new THREE.MeshStandardMaterial({ color: 0xffd69a, emissive: 0xf58d40, emissiveIntensity: 2.0 })
      );
      flame.position.y = 0.79;
      sconce.add(flame);
    }
  }

  // Entrance threshold and a pair of fluted doorposts.
  for (const x of [-3.5, 3.5]) {
    createPillar(scene, x, 13.35, trim, 0.72);
  }
  box(scene, 0.45, 0.3, 6.4, brass, [-3.75, 0.12, 13.65], { castShadow: false });
  box(scene, 0.45, 0.3, 6.4, brass, [3.75, 0.12, 13.65], { castShadow: false });

  // Aged hanging banners.
  const bannerMaterial = new THREE.MeshStandardMaterial({
    color: 0x4b3740,
    roughness: 0.97,
    side: THREE.DoubleSide,
    flatShading: true,
  });
  for (const x of [-11.8, 11.8]) {
    const banner = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 3.4, 2, 6), bannerMaterial);
    banner.position.set(x, 4.15, -13.15);
    banner.rotation.y = x < 0 ? 0.05 : -0.05;
    scene.add(banner);
    const pole = cylinder(scene, 0.055, 0.055, 2.2, brass, [x, 6.1, -13.15], 8);
    pole.rotation.z = Math.PI / 2;
  }

  // Light sources are intentionally restrained: warmth is concentrated in pockets.
  const moonFill = new THREE.DirectionalLight(0x8fa9c6, 1.8);
  moonFill.position.set(-8, 15, 10);
  moonFill.castShadow = true;
  moonFill.shadow.mapSize.set(1024, 1024);
  moonFill.shadow.camera.left = -24;
  moonFill.shadow.camera.right = 24;
  moonFill.shadow.camera.top = 22;
  moonFill.shadow.camera.bottom = -22;
  moonFill.shadow.bias = -0.00025;
  scene.add(moonFill);

  const ambient = new THREE.HemisphereLight(0x9ab3c1, 0x17141b, 1.15);
  scene.add(ambient);

  const entranceLight = new THREE.PointLight(0x5d8799, 1.1, 15, 2);
  entranceLight.position.set(0, 4.5, 12.6);
  scene.add(entranceLight);

  const mothPath = [
    v3(-5.2, 2.2, -9.0),
    v3(-4.2, 3.0, -11.2),
    v3(-1.3, 3.3, -11.7),
    v3(1.5, 3.2, -11.4),
    v3(4.4, 2.8, -10.8),
    v3(6.7, 2.8, -8.8),
    v3(4.5, 3.8, -7.0),
    v3(0, 4.0, -6.7),
    v3(-4.4, 3.4, -7.1),
  ];
  mothCurve = new THREE.CatmullRomCurve3(mothPath, true, 'catmullrom', 0.42);
  createMoth(scene);
  createDust(scene);

  collisionBodies.push(
    { x: -13.0, z: -11.8, radius: 0.95 },
    { x: 13.0, z: -11.8, radius: 0.95 },
    { x: -13.0, z: 8.0, radius: 0.95 },
    { x: 13.0, z: 8.0, radius: 0.95 }
  );

  return { stone, darkStone, trim, altarGlow };
}

function initRenderer() {
  renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: false,
    alpha: false,
    powerPreference: 'high-performance',
    stencil: false,
    depth: true,
  });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.35));
  renderer.setSize(window.innerWidth, window.innerHeight, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.12;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0b121a);
  scene.fog = new THREE.FogExp2(0x0c1520, 0.023);

  camera = new THREE.PerspectiveCamera(42, window.innerWidth / window.innerHeight, 0.1, 90);
  camera.position.set(0, 7.7, 17.2);

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.075;
  controls.enablePan = false;
  controls.minDistance = 6.4;
  controls.maxDistance = 15.5;
  controls.minPolarAngle = 0.42;
  controls.maxPolarAngle = 1.25;
  controls.rotateSpeed = 0.62;
  controls.zoomSpeed = 0.72;
  controls.target.set(0, 1.1, 9);
  controls.update();

  composer = new EffectComposer(renderer);
  const pixelPass = new RenderPixelatedPass(3, scene, camera);
  pixelPass.normalEdgeStrength = 0.32;
  pixelPass.depthEdgeStrength = 0.22;
  composer.addPass(pixelPass);

  const bloomPass = new UnrealBloomPass(
    new THREE.Vector2(window.innerWidth, window.innerHeight),
    0.22,
    0.45,
    0.82
  );
  composer.addPass(bloomPass);
  composer.addPass(new OutputPass());
}

function prepareCharacterMaterials(root) {
  root.traverse((object) => {
    if (!object.isMesh) return;
    object.castShadow = true;
    object.receiveShadow = true;
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    materials.forEach((material) => {
      if (!material) return;
      if (material.isMeshStandardMaterial || material.isMeshPhysicalMaterial) {
        material.roughness = Math.max(0.76, material.roughness || 0);
        material.metalness = Math.min(0.16, material.metalness || 0);
        material.envMapIntensity = 0.22;
        material.color.multiplyScalar(0.88);
        material.needsUpdate = true;
      }
    });
  });
}

function createPlayerPlaceholder() {
  const root = new THREE.Group();
  const body = new THREE.Mesh(
    new THREE.CapsuleGeometry(0.35, 0.9, 4, 8),
    new THREE.MeshStandardMaterial({ color: 0x54738a, roughness: 0.88, flatShading: true })
  );
  body.position.y = 0.85;
  body.castShadow = true;
  root.add(body);
  const head = new THREE.Mesh(
    new THREE.SphereGeometry(0.26, 10, 8),
    new THREE.MeshStandardMaterial({ color: 0xcbb99c, roughness: 0.9, flatShading: true })
  );
  head.position.y = 1.6;
  root.add(head);
  scene.add(root);
  playerRoot = root;
  playerReady = true;
  return root;
}

function setLocomotion(name, fadeDuration = 0.22) {
  const next = actions[name];
  if (!next || next === currentAction) return;
  next.reset();
  next.enabled = true;
  next.setEffectiveTimeScale(1);
  next.setEffectiveWeight(1);
  next.fadeIn(fadeDuration);
  next.play();
  if (currentAction) currentAction.fadeOut(fadeDuration);
  currentAction = next;
}

function loadCharacter() {
  return new Promise((resolve, reject) => {
    const loader = new GLTFLoader();
    loader.load(
      characterUrl,
      (gltf) => {
        playerRoot = new THREE.Group();
        playerRoot.name = 'NightDude_PlayerRoot';
        playerVisual = new THREE.Group();
        playerVisual.name = 'NightDude_Visual';
        playerVisual.scale.setScalar(WORLD.playerScale);
        // The source model faces +X. Rotate it so gameplay forward is local -Z.
        playerVisual.rotation.y = -Math.PI / 2;
        playerVisual.add(gltf.scene);
        playerRoot.add(playerVisual);
        playerRoot.position.set(0, 0, 9);
        playerRoot.rotation.y = Math.PI;
        scene.add(playerRoot);

        prepareCharacterMaterials(gltf.scene);
        mixer = new THREE.AnimationMixer(gltf.scene);
        gltf.animations.forEach((clip) => {
          const name = String(clip.name || '').toUpperCase();
          if (['IDLE', 'WALK', 'RUN'].includes(name)) {
            const action = mixer.clipAction(clip);
            action.setLoop(THREE.LoopRepeat, Infinity);
            action.clampWhenFinished = false;
            actions[name] = action;
          }
        });

        if (!actions.IDLE || !actions.WALK || !actions.RUN) {
          const clipNames = gltf.animations.map((clip) => clip.name).join(', ') || 'none';
          reject(new Error('The character GLB does not contain all locomotion clips. Found: ' + clipNames));
          return;
        }

        setLocomotion('IDLE', 0);
        playerReady = true;
        resolve(gltf);
      },
      (event) => {
        if (event.total > 0) {
          const percent = Math.round((event.loaded / event.total) * 100);
          loadingProgress.style.width = percent + '%';
          loadingCopy.textContent = 'Loading character — ' + percent + '%';
        }
      },
      reject
    );
  });
}

function addTouchPad() {
  if (!window.matchMedia('(pointer: coarse)').matches) return;
  const pad = document.createElement('div');
  pad.className = 'touch-pad';
  pad.innerHTML =
    '<button data-dir="forward" aria-label="Move forward">↑</button>' +
    '<button data-dir="left" aria-label="Move left">←</button>' +
    '<button data-dir="back" aria-label="Move back">↓</button>' +
    '<button data-dir="right" aria-label="Move right">→</button>';
  document.querySelector('#game').appendChild(pad);

  const mapping = { forward: 'forward', back: 'back', left: 'left', right: 'right' };
  pad.querySelectorAll('button').forEach((button) => {
    const direction = mapping[button.dataset.dir];
    const down = (event) => {
      event.preventDefault();
      input[direction] = true;
      button.classList.add('is-active');
      button.setPointerCapture?.(event.pointerId);
    };
    const up = (event) => {
      event.preventDefault();
      input[direction] = false;
      button.classList.remove('is-active');
    };
    button.addEventListener('pointerdown', down);
    button.addEventListener('pointerup', up);
    button.addEventListener('pointercancel', up);
    button.addEventListener('lostpointercapture', up);
  });
}

function bindInput() {
  const keyMap = {
    KeyW: 'forward',
    ArrowUp: 'forward',
    KeyS: 'back',
    ArrowDown: 'back',
    KeyA: 'left',
    ArrowLeft: 'left',
    KeyD: 'right',
    ArrowRight: 'right',
    ShiftLeft: 'run',
    ShiftRight: 'run',
  };

  window.addEventListener('keydown', (event) => {
    const action = keyMap[event.code];
    if (!action) return;
    event.preventDefault();
    input[action] = true;
  });

  window.addEventListener('keyup', (event) => {
    const action = keyMap[event.code];
    if (!action) return;
    event.preventDefault();
    input[action] = false;
  });

  window.addEventListener('blur', () => {
    Object.keys(input).forEach((key) => { input[key] = false; });
  });

  addTouchPad();
}

function isBlocked(x, z) {
  if (x < -WORLD.halfWidth + 1.0 || x > WORLD.halfWidth - 1.0) return true;
  if (z < -WORLD.halfDepth + 0.8 || z > WORLD.halfDepth - 0.8) return true;
  for (const body of collisionBodies) {
    const dx = x - body.x;
    const dz = z - body.z;
    if (dx * dx + dz * dz < body.radius * body.radius) return true;
  }
  return false;
}

function updatePlayer(delta) {
  if (!playerReady || !playerRoot) return;

  const vertical = (input.forward ? 1 : 0) - (input.back ? 1 : 0);
  const horizontal = (input.right ? 1 : 0) - (input.left ? 1 : 0);
  const move = new THREE.Vector3();

  if (vertical !== 0 || horizontal !== 0) {
    const cameraForward = new THREE.Vector3();
    camera.getWorldDirection(cameraForward);
    cameraForward.y = 0;
    cameraForward.normalize();
    const cameraRight = new THREE.Vector3().crossVectors(cameraForward, v3(0, 1, 0)).normalize();
    move.addScaledVector(cameraForward, vertical);
    move.addScaledVector(cameraRight, horizontal);
    move.normalize();
  }

  moving = move.lengthSq() > 0.001;
  running = moving && input.run;
  const speed = running ? WORLD.runSpeed : WORLD.walkSpeed;

  if (moving) {
    const nextX = playerRoot.position.x + move.x * speed * delta;
    const nextZ = playerRoot.position.z + move.z * speed * delta;
    if (!isBlocked(nextX, playerRoot.position.z)) playerRoot.position.x = nextX;
    if (!isBlocked(playerRoot.position.x, nextZ)) playerRoot.position.z = nextZ;

    targetYaw = Math.atan2(move.x, move.z);
    const angleDelta = Math.atan2(
      Math.sin(targetYaw - playerRoot.rotation.y),
      Math.cos(targetYaw - playerRoot.rotation.y)
    );
    playerRoot.rotation.y += angleDelta * (1 - Math.exp(-13 * delta));
  }

  const desiredAction = running ? 'RUN' : moving ? 'WALK' : 'IDLE';
  setLocomotion(desiredAction);

  const desiredTarget = v3(
    playerRoot.position.x,
    1.15 * WORLD.playerScale,
    playerRoot.position.z
  );
  const targetDelta = desiredTarget.clone().sub(controls.target);
  const followBlend = 1 - Math.exp(-5.8 * delta);
  const cameraShift = targetDelta.multiplyScalar(followBlend);
  controls.target.add(cameraShift);
  camera.position.add(cameraShift);

  if (mixer) mixer.update(delta);
}

function updateMoth(delta) {
  if (!moth || !mothCurve) return;
  const progress = (clockState.elapsed * 0.038) % 1;
  const point = mothCurve.getPointAt(progress);
  const tangent = mothCurve.getTangentAt(progress);
  moth.position.copy(point);
  moth.position.y += Math.sin(clockState.elapsed * 3.8) * 0.11;
  moth.rotation.y = Math.atan2(tangent.x, tangent.z);
  mothLeftWing.rotation.x = Math.sin(clockState.elapsed * 27) * 0.82;
  mothRightWing.rotation.x = -Math.sin(clockState.elapsed * 27) * 0.82;

  candles.forEach((candle) => {
    const active = progress > candle.threshold;
    if (active && !candle.lit) {
      candle.lit = true;
      statusCopy.textContent = 'A SMALL LIGHT HAS AWAKENED';
      showToast('THE CANDLES REMEMBER');
    }
    const target = candle.lit ? candle.baseIntensity : 0.08;
    candle.flameMaterial.emissiveIntensity = lerp(
      candle.flameMaterial.emissiveIntensity,
      target,
      1 - Math.exp(-4.5 * delta)
    );
    candle.light.intensity = lerp(
      candle.light.intensity,
      candle.lit ? 1.7 : 0.04,
      1 - Math.exp(-3.2 * delta)
    );
    const flicker = 1 + Math.sin(clockState.elapsed * 9 + candle.phase) * 0.055;
    candle.flame.scale.y = (candle.lit ? 1.45 : 0.85) * flicker;
    candle.flame.rotation.z = Math.sin(clockState.elapsed * 5 + candle.phase) * 0.08;
  });
}

function updateParticles(delta) {
  if (!particles || !particlePositions) return;
  const attr = particles.geometry.attributes.position;
  const array = attr.array;
  for (let i = 0; i < array.length / 3; i += 1) {
    const yIndex = i * 3 + 1;
    array[yIndex] += particlePositions[i] * delta;
    if (array[yIndex] > 8.2) {
      array[yIndex] = 0.25;
      array[i * 3] = (Math.random() - 0.5) * 32;
      array[i * 3 + 2] = (Math.random() - 0.5) * 24;
    }
  }
  attr.needsUpdate = true;
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.remove('is-hidden');
  window.clearTimeout(activeToastTimer);
  activeToastTimer = window.setTimeout(() => {
    toast.classList.add('is-hidden');
  }, 2500);
}

function handleStart() {
  started = true;
  introScreen.classList.add('is-hidden');
  hud.classList.remove('is-hidden');
  if (controls) controls.enabled = true;
  showToast('WANDER WHERE THE LIGHT TAKES YOU');
}

function handleResize() {
  if (!renderer || !camera) return;
  const width = window.innerWidth;
  const height = window.innerHeight;
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height, false);
  composer?.setSize(width, height);
}

function updateFps(delta) {
  clockState.fpsFrames += 1;
  clockState.fpsElapsed += delta;
  if (clockState.fpsElapsed >= 1) {
    const fps = Math.round(clockState.fpsFrames / clockState.fpsElapsed);
    fpsReadout.textContent = fps + ' FPS';
    clockState.fpsFrames = 0;
    clockState.fpsElapsed = 0;
  }
}

function animate(time) {
  const delta = clockState.lastFrame
    ? Math.min((time - clockState.lastFrame) / 1000, 0.05)
    : 0;
  clockState.lastFrame = time;
  clockState.elapsed += delta;

  if (controls) controls.update();
  if (started) updatePlayer(delta);
  else if (playerReady && playerRoot) {
    if (mixer) mixer.update(delta);
  }

  updateMoth(delta);
  updateParticles(delta);
  updateFps(delta);

  if (composer) composer.render();
  else if (renderer && scene && camera) renderer.render(scene, camera);
}

async function init() {
  try {
    initRenderer();
    buildSanctum();
    bindInput();

    loadingProgress.style.width = '8%';
    loadingCopy.textContent = 'Waking the sanctum…';

    await loadCharacter();
    loadingProgress.style.width = '100%';
    loadingCopy.textContent = 'The world is ready.';

    window.setTimeout(() => {
      loadingScreen.classList.add('is-hidden');
      introScreen.classList.remove('is-hidden');
    }, 350);

    enterButton.addEventListener('click', handleStart);
    window.addEventListener('resize', handleResize);
    renderer.setAnimationLoop(animate);
  } catch (error) {
    console.error(error);
    showError('The Sanctum could not be loaded. ' + (error?.message || String(error)));
    loadingCopy.textContent = 'Unable to prepare the world.';
  }
}

init();
